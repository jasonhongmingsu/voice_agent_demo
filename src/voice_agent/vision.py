from __future__ import annotations

import base64
import mimetypes
from pathlib import Path


MAX_IMAGE_BYTES = 8 * 1024 * 1024


def image_to_data_url(path: Path) -> str:
    resolved = path.expanduser().resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"图片不存在：{resolved}")
    size = resolved.stat().st_size
    if size > MAX_IMAGE_BYTES:
        raise ValueError(f"图片过大（{size} bytes），本原型限制为 8 MB")

    mime_type, _ = mimetypes.guess_type(resolved.name)
    if mime_type not in {"image/jpeg", "image/png", "image/webp", "image/gif"}:
        raise ValueError("仅支持 JPEG、PNG、WebP 或 GIF 图片")
    encoded = base64.b64encode(resolved.read_bytes()).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"

