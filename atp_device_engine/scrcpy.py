"""Standalone cross-platform Scrcpy H.264 stream & touch control manager."""

from __future__ import annotations

import logging
import os
import queue
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Optional

from atp_device_engine.adb_driver import AdbDriver, sanitize_adb_input_text

logger = logging.getLogger(__name__)

DEVICE_JAR_PATH = "/data/local/tmp/scrcpy-server.jar"
SCRCPY_SERVER_VERSION = "3.3.4"
DEFAULT_SCRCPY_MAX_SIZE = 1280
DEFAULT_SCRCPY_BITRATE = 6_000_000
DEFAULT_SCRCPY_MAX_FPS = 60
DEFAULT_SCRCPY_REMOTE_MAX_SIZE = 800
DEFAULT_SCRCPY_REMOTE_BITRATE = 1_000_000
DEFAULT_SCRCPY_REMOTE_MAX_FPS = 25

PORT_RANGE_START = 27284
PORT_RANGE_END = 27384

SCRCPY_CONTROL_MSG_TYPE_INJECT_KEYCODE = 0
SCRCPY_CONTROL_MSG_TYPE_INJECT_TEXT = 1
SCRCPY_CONTROL_MSG_TYPE_INJECT_TOUCH_EVENT = 2

SCRCPY_POINTER_ID_GENERIC_FINGER = -2
ANDROID_KEYEVENT_ACTION_DOWN = 0
ANDROID_KEYEVENT_ACTION_UP = 1
ANDROID_MOTION_EVENT_ACTION_UP = 1

SYNC_NAL_TYPES = frozenset({5, 7, 8})
CLIENT_QUEUE_MAXSIZE = 120


def resolve_scrcpy_server_jar(explicit_path: str | Path | None = None) -> Path | None:
    """Locate bundled ``scrcpy-server.jar`` across dev repo and desktop bundles."""
    candidates: list[Path] = []
    if explicit_path:
        candidates.append(Path(explicit_path))
    env_path = (os.environ.get("ATP_SCRCPY_SERVER_PATH") or "").strip()
    if env_path:
        candidates.append(Path(env_path))
    repo_root = Path(__file__).resolve().parent.parent
    candidates.extend(
        [
            repo_root / "desktop" / "resources" / "scrcpy-server.jar",
            repo_root / "backend" / "assets" / "scrcpy-server.jar",
        ]
    )
    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def _is_remote_serial(serial: str) -> bool:
    return ":" in str(serial or "").strip()


def _collect_h264_nal_types(data: bytes) -> set[int]:
    """Locate Annex-B start codes in C via bytes.find rather than byte-by-byte iteration."""
    nal_types: set[int] = set()
    length = len(data)
    pos = 0
    while True:
        start = data.find(b"\x00\x00\x01", pos)
        if start < 0:
            break
        nal_index = start + 3  # 4-byte start code 00 00 00 01 matches at +1 3-byte offset
        if nal_index < length:
            nal_types.add(data[nal_index] & 0x1F)
        pos = nal_index + 1
    if not nal_types and data:
        nal_types.add(data[0] & 0x1F)
    return nal_types


def _terminate_process(proc: Optional[subprocess.Popen[bytes]]) -> None:
    """Terminate a child process and reap it, escalating to kill on timeout."""
    if proc is None:
        return
    try:
        if proc.poll() is None:
            proc.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=1)
    except (OSError, subprocess.TimeoutExpired):
        pass
    finally:
        stderr = getattr(proc, "stderr", None)
        if stderr is not None and not getattr(stderr, "closed", False):
            try:
                stderr.close()
            except Exception:
                pass


class ScrcpyDeviceStreamState:
    """Active Scrcpy process + TCP sockets + subscriber queues for a single device."""

    def __init__(self, serial: str, local_port: int) -> None:
        self.serial = serial
        self.local_port = local_port
        self.scrcpy_process: Optional[subprocess.Popen[bytes]] = None
        self.video_socket: Optional[socket.socket] = None
        self.control_socket: Optional[socket.socket] = None
        self.control_lock = threading.Lock()
        self.stream_lock = threading.Lock()
        self.device_name: str = ""
        self.screen_width: int = 0
        self.screen_height: int = 0
        self.ready: bool = False
        self.running: bool = False
        self.error: Optional[str] = None
        self.reader_thread: Optional[threading.Thread] = None
        self.input_queues: list[ScrcpyClientQueue] = []
        self.sps_pps_packets: list[bytes] = []
        self.last_keyframe_packet: Optional[bytes] = None


def _update_h264_init_cache(dev_info: ScrcpyDeviceStreamState, data: bytes) -> set[int]:
    nal_types = _collect_h264_nal_types(data)
    if 7 in nal_types:
        dev_info.sps_pps_packets = []
        dev_info.last_keyframe_packet = None
    if 7 in nal_types or 8 in nal_types:
        if data not in dev_info.sps_pps_packets:
            dev_info.sps_pps_packets.append(data)
    if 5 in nal_types:
        dev_info.last_keyframe_packet = data
    return nal_types


def _get_h264_init_packets(dev_info: ScrcpyDeviceStreamState) -> list[bytes]:
    packets: list[bytes] = []
    seen: set[bytes] = set()
    for packet in dev_info.sps_pps_packets:
        if packet and packet not in seen:
            packets.append(packet)
            seen.add(packet)
    if dev_info.last_keyframe_packet and dev_info.last_keyframe_packet not in seen:
        packets.append(dev_info.last_keyframe_packet)
    return packets


class ScrcpyClientQueue:
    def __init__(self, maxsize: int = CLIENT_QUEUE_MAXSIZE) -> None:
        self.queue: queue.Queue[Optional[bytes]] = queue.Queue(maxsize=maxsize)
        self.awaiting_keyframe: bool = False
        self.active: bool = True

    def offer(self, data: bytes, nal_types: set[int], init_packets: Optional[list[bytes]] = None) -> bool:
        if not self.active:
            return False
        is_sync = bool(nal_types & SYNC_NAL_TYPES)
        if self.awaiting_keyframe:
            if not is_sync:
                return False
            self.awaiting_keyframe = False
            while not self.queue.empty():
                try:
                    self.queue.get_nowait()
                except queue.Empty:
                    break
            if init_packets:
                for init_pkt in init_packets:
                    if init_pkt == data:
                        continue
                    try:
                        self.queue.put_nowait(init_pkt)
                    except queue.Full:
                        break
        try:
            self.queue.put_nowait(data)
            return True
        except queue.Full:
            self.awaiting_keyframe = True
            return False

    def get(self, timeout: float = 1.0) -> Optional[bytes]:
        return self.queue.get(timeout=timeout)

    def close(self) -> None:
        self.active = False
        try:
            self.queue.put_nowait(None)
        except Exception:
            pass


class ScrcpyClientStream:
    """Subscriber stream handle returned to desktop WebSocket handlers."""

    def __init__(self, dev_info: ScrcpyDeviceStreamState, client_queue: ScrcpyClientQueue) -> None:
        self.dev_info = dev_info
        self.client_queue = client_queue

    def get_chunk(self, timeout: float = 1.0) -> Optional[bytes]:
        if not self.client_queue.active or not self.dev_info.running:
            return None
        try:
            return self.client_queue.get(timeout=timeout)
        except queue.Empty:
            return b""

    def close(self) -> None:
        self.client_queue.close()
        with self.dev_info.stream_lock:
            if self.client_queue in self.dev_info.input_queues:
                self.dev_info.input_queues.remove(self.client_queue)


def build_touch_control_packet(
    action: int,
    x: int,
    y: int,
    screen_width: int,
    screen_height: int,
    *,
    pointer_id: int = SCRCPY_POINTER_ID_GENERIC_FINGER,
    pressure: float = 1.0,
) -> bytes:
    safe_pressure = max(0.0, min(1.0, float(pressure)))
    pressure_u16 = int(round(safe_pressure * 0xFFFF))
    return b"".join(
        [
            struct.pack(">B", SCRCPY_CONTROL_MSG_TYPE_INJECT_TOUCH_EVENT),
            struct.pack(">B", int(action)),
            struct.pack(">q", int(pointer_id)),
            struct.pack(">I", max(0, int(x))),
            struct.pack(">I", max(0, int(y))),
            struct.pack(">H", max(0, int(screen_width))),
            struct.pack(">H", max(0, int(screen_height))),
            struct.pack(">H", pressure_u16),
            struct.pack(">I", 0),
            struct.pack(">I", 0),
        ]
    )


def build_keycode_control_packet(action: int, keycode: int, repeat: int = 0, meta_state: int = 0) -> bytes:
    return struct.pack(
        ">BBiii",
        SCRCPY_CONTROL_MSG_TYPE_INJECT_KEYCODE,
        int(action),
        int(keycode),
        int(repeat),
        int(meta_state),
    )


def build_text_control_packet(text: str) -> bytes:
    raw = text.encode("utf-8")
    return struct.pack(">BI", SCRCPY_CONTROL_MSG_TYPE_INJECT_TEXT, len(raw)) + raw


def _broadcast_video_packet(dev_info: ScrcpyDeviceStreamState, data: bytes) -> None:
    if not data:
        return
    with dev_info.stream_lock:
        nal_types = _update_h264_init_cache(dev_info, data)
        is_sync = bool(nal_types & SYNC_NAL_TYPES)
        init_packets = _get_h264_init_packets(dev_info) if is_sync else None
        for client_queue in list(dev_info.input_queues):
            client_queue.offer(data, nal_types, init_packets=init_packets)


class ScrcpyStreamManager:
    """Manages local USB Scrcpy H.264 video & control sockets over ``AdbDriver``."""

    def __init__(
        self,
        adb_driver: AdbDriver | None = None,
        scrcpy_jar_path: str | Path | None = None,
    ) -> None:
        self.adb_driver = adb_driver or AdbDriver()
        self.scrcpy_jar_path = resolve_scrcpy_server_jar(scrcpy_jar_path)
        self._devices: dict[str, ScrcpyDeviceStreamState] = {}
        self._connecting: set[str] = set()
        self._used_ports: set[int] = set()
        self._lock = threading.Lock()
        self._running = True

    def _adb_forward_host(self) -> str:
        sock_str = self.adb_driver.adb_server_socket or ""
        if sock_str.startswith("tcp:"):
            host, sep, _port = sock_str[4:].strip().rpartition(":")
            if sep and host:
                return host
        return "127.0.0.1"

    def _allocate_port(self) -> Optional[int]:
        with self._lock:
            for port in range(PORT_RANGE_START, PORT_RANGE_END):
                if port not in self._used_ports:
                    self._used_ports.add(port)
                    return port
        return None

    def _release_port(self, port: int) -> None:
        with self._lock:
            self._used_ports.discard(port)

    def _remove_adb_forward(self, serial: str, local_port: int) -> None:
        try:
            self.adb_driver.run("-s", serial, "forward", "--remove", f"tcp:{local_port}", timeout=5)
        except Exception:
            pass

    def _deploy_scrcpy_server(self, serial: str) -> bool:
        jar_path = self.scrcpy_jar_path or resolve_scrcpy_server_jar()
        if not jar_path or not jar_path.is_file():
            logger.error("scrcpy-server.jar not found")
            return False
        self.scrcpy_jar_path = jar_path
        remote_size = self.adb_driver.run("-s", serial, "shell", f"wc -c < {DEVICE_JAR_PATH} 2>/dev/null || echo 0")
        local_size = str(jar_path.stat().st_size)
        if (remote_size or "").strip() != local_size:
            push_res = self.adb_driver.run("-s", serial, "push", str(jar_path), DEVICE_JAR_PATH, timeout=30)
            if push_res is None:
                return False
        return True

    @staticmethod
    def _recv_exactly(sock: socket.socket, n: int) -> bytes:
        data = bytearray()
        while len(data) < n:
            chunk = sock.recv(n - len(data))
            if not chunk:
                raise ConnectionError("Scrcpy socket closed")
            data.extend(chunk)
        return bytes(data)

    def ensure_device_stream(
        self, serial: str, *, force_restart: bool = False, timeout: float = 12.0
    ) -> ScrcpyDeviceStreamState:
        if force_restart:
            self.cleanup_device(serial)
        with self._lock:
            dev = self._devices.get(serial)
            if dev and dev.ready and dev.running:
                return dev
            if serial not in self._connecting:
                self._connecting.add(serial)
                threading.Thread(target=self._connect_device_sync, args=(serial,), daemon=True).start()

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self._lock:
                dev = self._devices.get(serial)
                if dev and dev.ready and dev.running:
                    return dev
                if serial not in self._connecting and dev and dev.error:
                    raise RuntimeError(f"Scrcpy failed: {dev.error}")
            time.sleep(0.05)

        raise TimeoutError(f"Timed out waiting for Scrcpy stream for {serial}")

    def _connect_device_sync(self, serial: str) -> None:
        local_port = self._allocate_port()
        if not local_port:
            with self._lock:
                self._connecting.discard(serial)
            return

        dev_info = ScrcpyDeviceStreamState(serial, local_port)
        proc: Optional[subprocess.Popen[bytes]] = None
        video_sock: Optional[socket.socket] = None
        ctrl_sock: Optional[socket.socket] = None
        forward_added = False

        try:
            if not self._deploy_scrcpy_server(serial):
                dev_info.error = "Failed to deploy scrcpy-server.jar"
                self._release_port(local_port)
                with self._lock:
                    self._devices[serial] = dev_info
                    self._connecting.discard(serial)
                return

            self.adb_driver.run("-s", serial, "shell", "pkill -f scrcpy 2>/dev/null || true", timeout=5)
            time.sleep(0.15)
            if self.adb_driver.run("-s", serial, "forward", f"tcp:{local_port}", "localabstract:scrcpy") is None:
                dev_info.error = "ADB forward failed"
                self._release_port(local_port)
                with self._lock:
                    self._devices[serial] = dev_info
                    self._connecting.discard(serial)
                return
            forward_added = True

            is_remote = _is_remote_serial(serial)
            max_size = DEFAULT_SCRCPY_REMOTE_MAX_SIZE if is_remote else DEFAULT_SCRCPY_MAX_SIZE
            bitrate = DEFAULT_SCRCPY_REMOTE_BITRATE if is_remote else DEFAULT_SCRCPY_BITRATE
            max_fps = DEFAULT_SCRCPY_REMOTE_MAX_FPS if is_remote else DEFAULT_SCRCPY_MAX_FPS

            cmd = [
                self.adb_driver.adb_binary,
                "-s",
                serial,
                "shell",
                f"CLASSPATH={DEVICE_JAR_PATH}",
                "app_process",
                "/",
                "com.genymobile.scrcpy.Server",
                SCRCPY_SERVER_VERSION,
                "log_level=info",
                "tunnel_forward=true",
                "video=true",
                "audio=false",
                "control=true",
                "cleanup=false",
                f"max_size={max_size}",
                f"video_bit_rate={bitrate}",
                f"max_fps={max_fps}",
            ]
            creationflags = int(getattr(subprocess, "CREATE_NO_WINDOW", 0)) if sys.platform.startswith("win") else 0
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                env=self.adb_driver._subprocess_env(),
                creationflags=creationflags,
            )
            dev_info.scrcpy_process = proc

            forward_host = self._adb_forward_host()
            for _ in range(12):
                time.sleep(0.25)
                if proc.poll() is not None:
                    err = ""
                    if proc.stderr:
                        try:
                            err = proc.stderr.read().decode(errors="ignore")
                        finally:
                            try:
                                proc.stderr.close()
                            except Exception:
                                pass
                    dev_info.error = f"scrcpy server exited: {err[:200]}"
                    if forward_added:
                        self._remove_adb_forward(serial, local_port)
                    self._release_port(local_port)
                    with self._lock:
                        self._devices[serial] = dev_info
                        self._connecting.discard(serial)
                    return
                try:
                    video_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    video_sock.settimeout(2)
                    video_sock.connect((forward_host, local_port))
                    dummy = self._recv_exactly(video_sock, 1)
                    if dummy:
                        break
                except Exception:
                    if video_sock:
                        try:
                            video_sock.close()
                        except Exception:
                            pass
                    video_sock = None

            if not video_sock:
                dev_info.error = "Scrcpy video socket connect timeout"
                _terminate_process(proc)
                if forward_added:
                    self._remove_adb_forward(serial, local_port)
                self._release_port(local_port)
                with self._lock:
                    self._devices[serial] = dev_info
                    self._connecting.discard(serial)
                return

            ctrl_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            ctrl_sock.settimeout(3)
            ctrl_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            ctrl_sock.connect((forward_host, local_port))
            dev_info.control_socket = ctrl_sock

            name_bytes = self._recv_exactly(video_sock, 64)
            dev_info.device_name = name_bytes.rstrip(b"\x00").decode("utf-8", errors="ignore")
            dev_info.video_socket = video_sock

            codec_hdr = self._recv_exactly(video_sock, 12)
            if codec_hdr[:4] == b"h264":
                w, h = struct.unpack(">II", codec_hdr[4:12])
                dev_info.screen_width = int(w)
                dev_info.screen_height = int(h)
            else:
                dev_info.screen_width = 600
                dev_info.screen_height = 960

            dev_info.running = True
            dev_info.ready = True
            if proc is not None and proc.stderr is not None:
                stderr_pipe = proc.stderr

                def _drain_stderr(pipe=stderr_pipe) -> None:
                    try:
                        while pipe.read(4096):
                            pass
                    except Exception:
                        pass
                    finally:
                        try:
                            pipe.close()
                        except Exception:
                            pass

                threading.Thread(target=_drain_stderr, daemon=True, name=f"DesktopScrcpyStderr-{serial}").start()
            with self._lock:
                self._devices[serial] = dev_info
                self._connecting.discard(serial)
            self._start_video_reader(dev_info)
        except Exception as exc:
            logger.exception("Scrcpy start failed for %s", serial)
            dev_info.error = str(exc)
            dev_info.ready = False
            dev_info.running = False
            for s in (video_sock, ctrl_sock):
                if s:
                    try:
                        s.close()
                    except Exception:
                        pass
            _terminate_process(proc)
            if forward_added:
                self._remove_adb_forward(serial, local_port)
            self._release_port(local_port)
            with self._lock:
                self._devices[serial] = dev_info
                self._connecting.discard(serial)

    def _start_video_reader(self, dev_info: ScrcpyDeviceStreamState) -> None:
        def _reader_loop() -> None:
            sock = dev_info.video_socket
            if not sock:
                self.cleanup_device(dev_info.serial, expected_dev_info=dev_info)
                return
            sock.settimeout(5)
            try:
                first_12 = self._recv_exactly(sock, 12)
                use_raw_mode = first_12.startswith(b"\x00\x00\x00\x01")
                if use_raw_mode:
                    buf = bytearray(first_12)
                    start_code = b"\x00\x00\x00\x01"
                    while dev_info.running and self._running:
                        try:
                            chunk = sock.recv(65536)
                            if not chunk:
                                break
                            buf.extend(chunk)
                            while True:
                                pos = buf.find(start_code, 4)
                                if pos == -1:
                                    break
                                _broadcast_video_packet(dev_info, bytes(buf[:pos]))
                                buf = buf[pos:]
                        except socket.timeout:
                            continue
                        except Exception:
                            break
                else:
                    pending_hdr: Optional[bytes] = first_12
                    while dev_info.running and self._running:
                        try:
                            hdr = pending_hdr or self._recv_exactly(sock, 12)
                            pending_hdr = None
                            pkt_len = struct.unpack(">I", hdr[8:12])[0]
                            if pkt_len == 0 or pkt_len > 5 * 1024 * 1024:
                                continue
                            h264_data = self._recv_exactly(sock, pkt_len)
                            if h264_data:
                                _broadcast_video_packet(dev_info, h264_data)
                        except socket.timeout:
                            continue
                        except Exception:
                            break
            except Exception:
                pass
            finally:
                dev_info.ready = False
                dev_info.running = False
                self.cleanup_device(dev_info.serial, expected_dev_info=dev_info)

        thread = threading.Thread(target=_reader_loop, daemon=True, name=f"DesktopScrcpy-{dev_info.serial}")
        dev_info.reader_thread = thread
        thread.start()

    def create_client_stream(
        self,
        serial: str,
        *,
        force_restart: bool = False,
        timeout: float = 12.0,
    ) -> ScrcpyClientStream:
        dev_info = self.ensure_device_stream(serial, force_restart=force_restart, timeout=timeout)
        client_queue = ScrcpyClientQueue()
        with dev_info.stream_lock:
            for pkt in _get_h264_init_packets(dev_info):
                client_queue.offer(pkt, _collect_h264_nal_types(pkt))
            dev_info.input_queues.append(client_queue)
        return ScrcpyClientStream(dev_info, client_queue)

    def send_touch_event(
        self,
        serial: str,
        action: int,
        x: int,
        y: int,
        width: Optional[int] = None,
        height: Optional[int] = None,
    ) -> None:
        dev_info = self._devices.get(serial)
        if not dev_info or not dev_info.ready or not dev_info.control_socket:
            raise ValueError(f"Device {serial} scrcpy control socket is not ready")
        w = max(1, int(width or dev_info.screen_width or 1080))
        h = max(1, int(height or dev_info.screen_height or 1920))
        clamped_x = min(w - 1, max(0, int(x)))
        clamped_y = min(h - 1, max(0, int(y)))
        pressure = 0.0 if int(action) == ANDROID_MOTION_EVENT_ACTION_UP else 1.0
        packet = build_touch_control_packet(int(action), clamped_x, clamped_y, w, h, pressure=pressure)
        with dev_info.control_lock:
            dev_info.control_socket.sendall(packet)

    def send_key_event(self, serial: str, keycode: int) -> None:
        dev_info = self._devices.get(serial)
        if dev_info and dev_info.ready and dev_info.control_socket:
            down_pkt = build_keycode_control_packet(ANDROID_KEYEVENT_ACTION_DOWN, int(keycode))
            up_pkt = build_keycode_control_packet(ANDROID_KEYEVENT_ACTION_UP, int(keycode))
            with dev_info.control_lock:
                dev_info.control_socket.sendall(down_pkt + up_pkt)
            return
        self.adb_driver.run("-s", serial, "shell", "input", "keyevent", str(int(keycode)), timeout=5)

    def send_text_event(self, serial: str, text: str) -> None:
        if not text:
            return
        dev_info = self._devices.get(serial)
        if dev_info and dev_info.ready and dev_info.control_socket:
            packet = build_text_control_packet(text)
            with dev_info.control_lock:
                dev_info.control_socket.sendall(packet)
            return
        safe_text = sanitize_adb_input_text(text)
        if safe_text:
            self.adb_driver.run("-s", serial, "shell", "input", "text", safe_text, timeout=5)

    def cleanup_device(
        self,
        serial: str,
        *,
        expected_dev_info: Optional[ScrcpyDeviceStreamState] = None,
    ) -> None:
        dev_info: Optional[ScrcpyDeviceStreamState]
        with self._lock:
            current = self._devices.get(serial)
            if expected_dev_info is not None:
                if current is expected_dev_info:
                    self._devices.pop(serial, None)
                    self._connecting.discard(serial)
                dev_info = expected_dev_info
            else:
                dev_info = self._devices.pop(serial, None)
                self._connecting.discard(serial)
        if not dev_info:
            return
        dev_info.running = False
        dev_info.ready = False
        for sock in (dev_info.video_socket, dev_info.control_socket):
            if sock:
                try:
                    sock.close()
                except Exception:
                    pass
        dev_info.video_socket = None
        dev_info.control_socket = None
        proc = dev_info.scrcpy_process
        dev_info.scrcpy_process = None
        local_port = dev_info.local_port
        dev_info.local_port = 0
        try:
            _terminate_process(proc)
        finally:
            if local_port:
                try:
                    self._remove_adb_forward(serial, local_port)
                finally:
                    self._release_port(local_port)

    def active_serials(self) -> set[str]:
        """Return serials currently backed by a live local Scrcpy stream."""
        with self._lock:
            return {serial for serial, state in self._devices.items() if state.ready and state.running}

    def cleanup_all(self) -> None:
        self._running = False
        with self._lock:
            serials = list(self._devices.keys())
        for serial in serials:
            self.cleanup_device(serial)
