"""Optional overflow to Groq's hosted Whisper when the local queue backs up.

Enabled only when GROQ_API_KEY is set. Any Groq failure raises, and the caller
falls back to the local queue, so Groq being down never fails a request.
"""
import httpx

from . import config

URL = "https://api.groq.com/openai/v1/audio/transcriptions"

# OpenAI-style verbose_json returns the language as a name ("spanish"); we return codes ("es").
_NAMES = {
    "english": "en", "chinese": "zh", "german": "de", "spanish": "es", "russian": "ru",
    "korean": "ko", "french": "fr", "japanese": "ja", "portuguese": "pt", "turkish": "tr",
    "polish": "pl", "catalan": "ca", "dutch": "nl", "arabic": "ar", "swedish": "sv",
    "italian": "it", "indonesian": "id", "hindi": "hi", "finnish": "fi", "vietnamese": "vi",
    "hebrew": "he", "ukrainian": "uk", "greek": "el", "malay": "ms", "czech": "cs",
    "romanian": "ro", "danish": "da", "hungarian": "hu", "tamil": "ta", "norwegian": "no",
    "thai": "th", "urdu": "ur", "croatian": "hr", "bulgarian": "bg", "lithuanian": "lt",
    "latin": "la", "maori": "mi", "malayalam": "ml", "welsh": "cy", "slovak": "sk",
    "telugu": "te", "persian": "fa", "latvian": "lv", "bengali": "bn", "serbian": "sr",
    "azerbaijani": "az", "slovenian": "sl", "kannada": "kn", "estonian": "et",
    "macedonian": "mk", "breton": "br", "basque": "eu", "icelandic": "is", "armenian": "hy",
    "nepali": "ne", "mongolian": "mn", "bosnian": "bs", "kazakh": "kk", "albanian": "sq",
    "swahili": "sw", "galician": "gl", "marathi": "mr", "punjabi": "pa", "sinhala": "si",
    "khmer": "km", "shona": "sn", "yoruba": "yo", "somali": "so", "afrikaans": "af",
    "occitan": "oc", "georgian": "ka", "belarusian": "be", "tajik": "tg", "sindhi": "sd",
    "gujarati": "gu", "amharic": "am", "yiddish": "yi", "lao": "lo", "uzbek": "uz",
    "faroese": "fo", "haitian creole": "ht", "pashto": "ps", "turkmen": "tk", "nynorsk": "nn",
    "maltese": "mt", "sanskrit": "sa", "luxembourgish": "lb", "myanmar": "my", "tibetan": "bo",
    "tagalog": "tl", "malagasy": "mg", "assamese": "as", "tatar": "tt", "hawaiian": "haw",
    "lingala": "ln", "hausa": "ha", "bashkir": "ba", "javanese": "jw", "sundanese": "su",
    "cantonese": "yue",
}

client: httpx.AsyncClient | None = None


def enabled() -> bool:
    return bool(config.GROQ_API_KEY)


def start():
    global client
    if enabled():
        client = httpx.AsyncClient(
            timeout=config.GROQ_TIMEOUT,
            headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"},
        )


async def stop():
    if client:
        await client.aclose()


async def transcribe(data: bytes, filename: str, language: str | None, prompt: str | None):
    """Returns (text, segments, language_code) in the same shape as the local path."""
    form = {"model": config.GROQ_MODEL, "response_format": "verbose_json", "temperature": "0"}
    if language:
        form["language"] = language
    if prompt:
        form["prompt"] = prompt
    r = await client.post(URL, data=form, files={"file": (filename, data)})
    if r.status_code != 200:
        raise RuntimeError(f"Groq HTTP {r.status_code}: {r.text[:200]}")
    body = r.json()
    segs = [
        {"id": i, "start": round(s["start"], 2), "end": round(s["end"], 2), "text": s["text"].strip()}
        for i, s in enumerate(body.get("segments") or [])
    ]
    lang = (body.get("language") or language or "").lower()
    return body.get("text", "").strip(), segs, _NAMES.get(lang, lang) or None
