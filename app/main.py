"""OpenAI-compatible transcription gateway in front of faster-whisper."""
import asyncio
import logging
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from faster_whisper import WhisperModel, decode_audio
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import config, db, groq, tokens

log = logging.getLogger("uvicorn.error")

model: WhisperModel | None = None
# The executors are the queue: jobs wait here for a free worker.
decode_pool = ThreadPoolExecutor(max_workers=2)
whisper_pool = ThreadPoolExecutor(max_workers=config.WORKERS)
# Only touched from the event loop thread, so no locks needed.
in_flight = 0
in_flight_by_key: dict[int, int] = defaultdict(int)
local_jobs = 0  # jobs running or waiting on whisper_pool; decides Groq overflow
# Rolling averages of how long one job takes (work only, not queue time), for /v1/status.
avg_local_s = 8.0
avg_groq_s = 2.0


def _ewma(old: float, new: float, alpha: float = 0.3) -> float:
    return old + alpha * (new - old)


def _timed(fn, *args):
    started = time.monotonic()
    result = fn(*args)
    return result, time.monotonic() - started


def overflow_to_groq() -> bool:
    return groq.enabled() and local_jobs >= config.WORKERS + config.GROQ_OVERFLOW_WAITING


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global model
    model = WhisperModel(
        config.MODEL,
        device="cpu",
        compute_type="int8",
        cpu_threads=config.THREADS,
        num_workers=config.WORKERS,  # lets WORKERS transcribe() calls run in parallel
    )
    groq.start()
    yield
    await groq.stop()


app = FastAPI(title="snapie-whisper", lifespan=lifespan, docs_url=None, redoc_url=None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_origin_regex=config.CORS_ORIGIN_REGEX,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.exception_handler(StarletteHTTPException)
async def openai_style_errors(_req, exc: StarletteHTTPException):
    return JSONResponse(
        {"error": {"message": exc.detail, "code": exc.status_code}},
        status_code=exc.status_code,
        headers=exc.headers,
    )


def authenticate(authorization: str | None, allow_token: bool = True):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Missing 'Authorization: Bearer <key>' header")
    cred = authorization[7:].strip()
    if cred.startswith("tok_"):
        if not allow_token:
            raise HTTPException(403, "This endpoint needs an API key, not a token")
        key_id = tokens.verify(cred)
        key = db.get_key(key_id) if key_id else None
    else:
        key = db.find_key(cred)
    if not key or key["revoked_at"]:
        raise HTTPException(401, "Invalid or revoked credentials")
    return key


def run_transcription(audio, language: str | None, prompt: str | None):
    segments, info = model.transcribe(
        audio,
        language=language or None,
        initial_prompt=prompt or None,  # good place for custom vocabulary
        beam_size=config.BEAM_SIZE,
        vad_filter=True,  # skip silence; big speed win for dictation
    )
    segs = [
        {"id": i, "start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()}
        for i, s in enumerate(segments)  # consuming the generator does the actual work
    ]
    text = " ".join(s["text"] for s in segs).strip()
    return text, segs, info.language


@app.get("/health")
async def health():
    return {
        "ok": model is not None,
        "model": config.MODEL,
        "in_flight": in_flight,
        "local_jobs": local_jobs,
        "groq_overflow": groq.enabled(),
    }


@app.get("/v1/status")
async def status():
    """Public load signal: how long a request sent now should take. No auth, no audio."""
    if in_flight >= config.MAX_QUEUE:
        return {"accepting": False, "busy": True, "estimated_wait_seconds": None, "estimated_seconds": None}
    if overflow_to_groq():
        wait, total = 0.0, avg_groq_s
    else:
        # Jobs ahead of a new one run WORKERS at a time; each full batch ahead adds one job's time.
        wait = (local_jobs // config.WORKERS) * avg_local_s
        total = wait + avg_local_s
    return {
        "accepting": True,
        "busy": wait > 0,
        "estimated_wait_seconds": round(wait),
        "estimated_seconds": round(total),
    }


@app.post("/v1/audio/transcriptions")
async def transcriptions(
    file: UploadFile = File(...),
    model_name: str = Form("whisper-1", alias="model"),  # accepted for OpenAI SDK compat; ignored
    language: str | None = Form(None),
    prompt: str | None = Form(None),
    response_format: str = Form("json"),
    authorization: str | None = Header(None),
):
    global in_flight, local_jobs, avg_local_s, avg_groq_s
    key = authenticate(authorization)
    key_id = key["id"]

    if response_format not in ("json", "text", "verbose_json"):
        raise HTTPException(400, "response_format must be json, text or verbose_json")
    if file.size is not None and file.size > config.MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"File larger than {config.MAX_UPLOAD_BYTES // 1048576} MB")
    if in_flight >= config.MAX_QUEUE:
        raise HTTPException(503, "Server busy, try again shortly", headers={"Retry-After": "5"})
    if in_flight_by_key[key_id] >= config.MAX_JOBS_PER_KEY:
        raise HTTPException(429, "Too many requests in flight for this key")

    in_flight += 1
    in_flight_by_key[key_id] += 1
    loop = asyncio.get_running_loop()
    try:
        try:
            audio = await loop.run_in_executor(decode_pool, decode_audio, file.file)
        except Exception as e:
            log.warning("decode failed: %r", e)
            raise HTTPException(400, "Could not decode audio file")
        duration = len(audio) / 16000
        if duration > config.MAX_AUDIO_SECONDS:
            raise HTTPException(413, f"Audio longer than {config.MAX_AUDIO_SECONDS} seconds")

        result, used_model = None, config.MODEL
        if overflow_to_groq():
            try:
                started = time.monotonic()
                file.file.seek(0)
                result = await groq.transcribe(
                    file.file.read(), file.filename or "audio", language, prompt
                )
                work_s = time.monotonic() - started
                avg_groq_s = _ewma(avg_groq_s, work_s)
                used_model = f"groq:{config.GROQ_MODEL}"
            except Exception as e:
                log.warning("groq overflow failed, running locally: %r", e)
        if result is None:
            local_jobs += 1
            try:
                result, work_s = await loop.run_in_executor(
                    whisper_pool, _timed, run_transcription, audio, language, prompt
                )
            finally:
                local_jobs -= 1
            avg_local_s = _ewma(avg_local_s, work_s)
        text, segs, lang = result
        db.record_usage(key_id, duration, work_s, used_model, lang)
    finally:
        in_flight -= 1
        in_flight_by_key[key_id] -= 1
        await file.close()  # upload is a temp file; nothing is kept on disk

    if response_format == "text":
        return PlainTextResponse(text)
    body = {"text": text, "language": lang, "duration": round(duration, 2)}
    if response_format == "verbose_json":
        body["segments"] = segs
    return body


class TokenRequest(BaseModel):
    ttl: int = 300


@app.post("/v1/tokens")
async def create_token(req: TokenRequest | None = None, authorization: str | None = Header(None)):
    key = authenticate(authorization, allow_token=False)
    ttl = max(10, min((req or TokenRequest()).ttl, config.MAX_TOKEN_TTL))
    token, exp = tokens.mint(key["id"], ttl)
    return {"token": token, "expires_at": exp}
