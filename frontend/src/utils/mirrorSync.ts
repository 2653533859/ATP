export type MirrorSyncEvent = {
  type: 'popout-opened' | 'lease-acquired' | 'lease-released'
  deviceId: number
  serial?: string
}

const MIRROR_SYNC_CHANNEL = 'atp:device-mirror-sync'

/**
 * Broadcast mirror pop-out and control-lease transitions across desktop Electron windows
 * so main workbench views immediately stop duplicate streams and refresh device state.
 */
export function publishMirrorSyncEvent(event: MirrorSyncEvent): void {
  if (typeof BroadcastChannel === 'undefined') return
  try {
    const channel = new BroadcastChannel(MIRROR_SYNC_CHANNEL)
    channel.postMessage(event)
    channel.close()
  } catch {
    // Ignore environments where BroadcastChannel is blocked
  }
}

export function subscribeMirrorSyncEvent(handler: (event: MirrorSyncEvent) => void): () => void {
  if (typeof BroadcastChannel === 'undefined') return () => undefined
  try {
    const channel = new BroadcastChannel(MIRROR_SYNC_CHANNEL)
    channel.onmessage = (msg: MessageEvent<MirrorSyncEvent>) => {
      if (msg.data && typeof msg.data.deviceId === 'number' && typeof msg.data.type === 'string') {
        handler(msg.data)
      }
    }
    return () => {
      try {
        channel.close()
      } catch {
        // Ignore close errors
      }
    }
  } catch {
    return () => undefined
  }
}
