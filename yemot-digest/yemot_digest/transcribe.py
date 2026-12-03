"""תמלול אודיו טלפוני בעברית.

שלושה ספקים. העדיפות שלי היא 'local' כשחשוב שההקלטות לא יצאו מהמחשב,
ו-'groq' כשחשוב שזה יהיה פשוט וזול.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import requests

# שמות המודלים העבריים לא אומתו מול huggingface (חסום בסביבה שבה נכתב הקוד).
# מנסים לפי הסדר; "large-v3" בסוף הוא וויספר הרגיל — תמיד קיים, פחות טוב
# בעברית, אבל מבטיח שהתמלול המקומי לא נתקע על שם שגוי.
LOCAL_ASR_CANDIDATES = [
    "ivrit-ai/whisper-large-v3-turbo-ct2",
    "ivrit-ai/whisper-large-v3-ct2",
    "ivrit-ai/faster-whisper-v2-d4",
    "large-v3",
]

GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
OPENAI_URL = "https://api.openai.com/v1/audio/transcriptions"

# מכוון את המודל לעברית חרדית/דתית, שבה נופלים הרבה תמלולים.
PROMPT_HE = (
    "הודעה קולית בעברית. אפשריים: מזל טוב, בשורה, ברית, בר מצווה, אירוסין, "
    "לשון הרע, רפואה שלמה, בעזרת השם, תהילים, שבת, ישיבה, כולל, שמחה."
)


class TranscriptionError(RuntimeError):
    pass


def ensure_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise TranscriptionError(
            "ffmpeg לא מותקן. ב-Windows:  winget install Gyan.FFmpeg\n"
            "(צריך אותו כדי להמיר את ה-WAV הטלפוני לקובץ קטן לתמלול)"
        )
    return exe


def to_mp3(src: Path, dst: Path) -> Path:
    """המרה ל-mp3 מונו 16kHz: קטן להעלאה, ונוח לנגן בדף."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [ensure_ffmpeg(), "-y", "-loglevel", "error", "-i", str(src),
         "-ac", "1", "-ar", "16000", "-b:a", "32k", str(dst)],
        check=True,
    )
    return dst


def duration_seconds(src: Path) -> float | None:
    probe = shutil.which("ffprobe")
    if not probe:
        return None
    try:
        out = subprocess.run(
            [probe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(src)],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        return float(out)
    except (subprocess.CalledProcessError, ValueError):
        return None


def transcribe(audio: Path, *, provider: str, groq_key: str = "",
               openai_key: str = "", local_model: str = "") -> str:
    if provider == "groq":
        return _via_openai_compatible(audio, GROQ_URL, groq_key,
                                      "whisper-large-v3", "GROQ_API_KEY")
    if provider == "openai":
        return _via_openai_compatible(audio, OPENAI_URL, openai_key,
                                      "whisper-1", "OPENAI_API_KEY")
    if provider == "local":
        return _via_faster_whisper(audio, local_model)
    raise TranscriptionError(f"ספק תמלול לא מוכר: {provider!r}")


def _via_openai_compatible(audio: Path, url: str, key: str,
                           model: str, key_name: str) -> str:
    if not key:
        raise TranscriptionError(f"חסר {key_name} בקובץ .env")
    with audio.open("rb") as fh:
        resp = requests.post(
            url,
            headers={"Authorization": f"Bearer {key}"},
            files={"file": (audio.name, fh, "audio/mpeg")},
            data={"model": model, "language": "he", "prompt": PROMPT_HE,
                  "response_format": "json", "temperature": "0"},
            timeout=300,
        )
    if resp.status_code >= 400:
        raise TranscriptionError(f"תמלול נכשל ({resp.status_code}): {resp.text[:300]}")
    return (resp.json().get("text") or "").strip()


_LOCAL_CACHE: dict[str, object] = {}


def loaded_local_model_name() -> str:
    """שם המודל שנטען בפועל, אחרי ש-_load_local רץ."""
    return str(_LOCAL_CACHE.get("__name__", ""))


def _load_local(preferred: str):
    """טוען את המודל הראשון שקיים, ונופל לוויספר רגיל אם אף אחד לא נמצא."""
    if "__model__" in _LOCAL_CACHE:
        return _LOCAL_CACHE["__model__"]
    try:
        from faster_whisper import WhisperModel  # type: ignore
    except ImportError as exc:
        raise TranscriptionError(
            "למצב local צריך:  pip install faster-whisper") from exc

    candidates = [preferred] if preferred else []
    candidates += [c for c in LOCAL_ASR_CANDIDATES if c != preferred]
    tried = []
    for name in candidates:
        try:
            model = WhisperModel(name, device="auto", compute_type="int8")
        except Exception as exc:  # שם לא קיים / הורדה נכשלה
            tried.append(f"{name}: {type(exc).__name__}")
            continue
        _LOCAL_CACHE["__model__"] = model
        _LOCAL_CACHE["__name__"] = name
        return model
    raise TranscriptionError("לא נטען שום מודל תמלול מקומי:\n  " + "\n  ".join(tried))


def _via_faster_whisper(audio: Path, model_name: str) -> str:
    model = _load_local(model_name)
    segments, _info = model.transcribe(  # type: ignore[union-attr]
        str(audio), language="he", initial_prompt=PROMPT_HE, vad_filter=True,
    )
    return " ".join(seg.text.strip() for seg in segments).strip()
