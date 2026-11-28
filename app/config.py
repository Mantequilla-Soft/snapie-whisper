import os
from pathlib import Path


def _int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


MODEL = os.environ.get("WHISPER_MODEL", "small")
WORKERS = _int("WHISPER_WORKERS", 2)
THREADS = _int("WHISPER_THREADS", 4)
BEAM_SIZE = _int("BEAM_SIZE", 5)
MAX_UPLOAD_BYTES = _int("MAX_UPLOAD_MB", 25) * 1024 * 1024
MAX_AUDIO_SECONDS = _int("MAX_AUDIO_SECONDS", 600)
MAX_QUEUE = _int("MAX_QUEUE", 20)
MAX_JOBS_PER_KEY = _int("MAX_JOBS_PER_KEY", 2)
CORS_ORIGINS = [o.strip() for o in os.environ.get("CORS_ORIGINS", "*").split(",") if o.strip()]
# Extra origins by pattern, e.g. any localhost port for testing. Empty = off.
CORS_ORIGIN_REGEX = os.environ.get("CORS_ORIGIN_REGEX", "").strip() or None
MAX_TOKEN_TTL = 600

# Optional overflow to Groq; off unless GROQ_API_KEY is set.
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.environ.get("GROQ_MODEL", "whisper-large-v3-turbo")
GROQ_OVERFLOW_WAITING = _int("GROQ_OVERFLOW_WAITING", 2)  # local jobs waiting before new ones go to Groq
GROQ_TIMEOUT = _int("GROQ_TIMEOUT", 60)  # browser tokens live at most 10 minutes

DATA_DIR = Path(os.environ.get("DATA_DIR", "./data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
