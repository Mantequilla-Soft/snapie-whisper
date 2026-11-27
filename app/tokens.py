"""Short-lived signed tokens so browsers never see a real API key.

Your backend calls POST /v1/tokens with its sk_ key, hands the tok_ to the
browser, and the browser uploads audio directly with it.
"""
import base64
import hashlib
import hmac
import json
import secrets
import time

from .config import DATA_DIR

_SECRET_FILE = DATA_DIR / "token_secret"


def _secret() -> bytes:
    if not _SECRET_FILE.exists():
        _SECRET_FILE.write_text(secrets.token_hex(32))
        _SECRET_FILE.chmod(0o600)
    return _SECRET_FILE.read_text().strip().encode()


SECRET = _secret()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _sign(payload: str) -> str:
    return _b64(hmac.new(SECRET, payload.encode(), hashlib.sha256).digest())


def mint(key_id: int, ttl: int) -> tuple[str, int]:
    exp = int(time.time()) + ttl
    payload = _b64(json.dumps({"k": key_id, "exp": exp}).encode())
    return f"tok_{payload}.{_sign(payload)}", exp


def verify(token: str) -> int | None:
    """Return the key id the token was minted for, or None if invalid/expired."""
    try:
        payload, sig = token.removeprefix("tok_").split(".", 1)
        if not hmac.compare_digest(sig, _sign(payload)):
            return None
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return data["k"] if data["exp"] > time.time() else None
    except (ValueError, KeyError):
        return None
