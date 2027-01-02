FROM python:3.12-slim-bookworm

WORKDIR /app

# 系统依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev android-tools-adb \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt .
# GHSA-rr9w-vmjp-9cg9: omit optional ImageMath in the image only, retaining Pillow's package metadata.
RUN pip install --no-cache-dir -r requirements.txt \
    && pil_dir="$(python -c 'import PIL; print(PIL.__path__[0])')" \
    && rm -f "$pil_dir"/ImageMath.py "$pil_dir"/__pycache__/ImageMath.*.pyc "$pil_dir"/_imagingmath*.so \
    && python -c "from importlib.util import find_spec; from PIL import Image; assert not any(map(find_spec, ('PIL.ImageMath', 'PIL._imagingmath')))" \
    && playwright install chromium --with-deps

COPY atp_device_engine ./atp_device_engine
COPY backend/ .

# 默认启动前应用有界 Alembic 重试；完整 Compose 栈由独立 migrate 服务先行迁移。
RUN chmod 0755 /app/docker-start.sh
ENTRYPOINT ["/app/docker-start.sh"]
CMD ["serve"]
