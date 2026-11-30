"""What the entrypoint needs from AWS: the S3 frame reader and the start-up that reads the key from SSM."""

from app.runtime.frames import ALLOWED_PREFIXES, MAX_OBJECT_BYTES, FrameReadError, S3FrameReader
from app.runtime.startup import AiRuntime, LazyRuntime, StartupError, start

__all__ = [
    "ALLOWED_PREFIXES",
    "MAX_OBJECT_BYTES",
    "AiRuntime",
    "FrameReadError",
    "LazyRuntime",
    "S3FrameReader",
    "StartupError",
    "start",
]
