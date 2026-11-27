# snapie-whisper

A self-hosted speech-to-text API for a CPU VPS. It speaks the OpenAI transcription API, so any OpenAI SDK works by changing the base URL. It runs as one container with no extra monthly cost.

- `POST /v1/audio/transcriptions`: upload audio, get text back (OpenAI-compatible)
- `POST /v1/tokens`: trade an API key for a short-lived browser token
- `GET /health`

Every caller has their own API key (stored hashed in SQLite). Usage is logged per key as audio seconds. Audio is never written to disk: it's held in a temp upload and dropped after transcription.

## Setup on the VPS

```bash
cp .env.example .env          # pick the model etc.
docker compose up -d --build  # first start downloads the model into ./models
docker compose logs -f        # wait for "Application startup complete"
```

Then expose it with Nginx and get a certificate. See `nginx-snapie-whisper.conf`.

## API keys and usage

```bash
docker compose exec api python -m app.cli create "snapie"
docker compose exec api python -m app.cli list
docker compose exec api python -m app.cli revoke 3
docker compose exec api python -m app.cli usage --days 30
```

## Calling it

Server-side, with the OpenAI SDK:

```python
from openai import OpenAI
client = OpenAI(base_url="https://whisper.example.com/v1", api_key="sk_...")
r = client.audio.transcriptions.create(model="whisper-1", file=open("clip.webm", "rb"))
print(r.text)
```

curl:

```bash
curl https://whisper.example.com/v1/audio/transcriptions \
  -H "Authorization: Bearer sk_..." \
  -F file=@clip.webm -F response_format=json
```

Form fields: `file` (required), `language` (e.g. `es`; detected automatically if omitted), `prompt` (words to bias towards, which is useful for names and jargon), `response_format` (`json`, `text` or `verbose_json` with segments). `model` is accepted and ignored, since the server runs whichever model is set in `.env`.

The `json` response is `{"text", "language", "duration"}`.

### From a browser (never put an `sk_` key in frontend code)

1. Your backend gets a token, which lasts up to 10 minutes:
   ```bash
   curl -X POST https://whisper.example.com/v1/tokens \
     -H "Authorization: Bearer sk_..." -H "Content-Type: application/json" -d '{"ttl": 300}'
   # {"token": "tok_...", "expires_at": 1764200000}
   ```
2. The browser uploads directly with the token:
   ```js
   const form = new FormData();
   form.append("file", audioBlob, "recording.webm");
   const res = await fetch("https://whisper.example.com/v1/audio/transcriptions", {
     method: "POST",
     headers: { Authorization: `Bearer ${token}` },
     body: form,
   });
   const { text, language } = await res.json();
   ```

Usage made with a token counts against the key that created it. Revoking a key also kills its tokens. Set `CORS_ORIGINS` in `.env` to your site's domains.

## Limits and errors

| Status | When |
|---|---|
| 401 | missing, invalid or revoked key/token |
| 413 | upload > `MAX_UPLOAD_MB` or audio > `MAX_AUDIO_SECONDS` |
| 429 | this key already has `MAX_JOBS_PER_KEY` jobs in flight |
| 503 | `MAX_QUEUE` jobs in flight server-wide (with `Retry-After`) |

Errors look like OpenAI's: `{"error": {"message": "...", "code": 401}}`.

## Picking a model

Put a few clips that sound like real usage into `./clips` (10s, 30s, 60s), then:

```bash
docker compose stop api
docker compose run --rm -v ./clips:/clips api python -m app.bench /clips
docker compose start api
```

It prints how many times faster than realtime each model runs on your CPU. For live dictation, pick the most accurate model that still runs at least about 3x realtime, set it in `.env`, and `docker compose up -d`.

## Tuning for the 10-core VPS

The defaults are 2 workers × 4 threads, capped at 8 CPUs and 6 GB RAM, which leaves 2 cores for the rest of the box. To change it, edit `WHISPER_WORKERS`/`WHISPER_THREADS` in `.env` and `cpus:` in `docker-compose.yml`. Keep `uvicorn --workers 1`: the queue and limits live in that one process.

Back up `./data`. It holds the keys, the usage history and the token signing secret.
