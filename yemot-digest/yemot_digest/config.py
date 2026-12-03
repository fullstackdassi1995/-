"""קריאת הגדרות מתוך .env / משתני סביבה."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path | None = None) -> None:
    """טעינה מינימלית של .env בלי תלות חיצונית. לא דורס משתני סביבה קיימים."""
    path = path or ROOT / ".env"
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


@dataclass(frozen=True)
class Config:
    username: str
    password: str
    path: str
    asr_provider: str
    groq_api_key: str
    openai_api_key: str
    local_asr_model: str
    data_dir: Path

    @property
    def token(self) -> str:
        """ימות מצפה ל-token בצורת 'מספר:סיסמה'."""
        return f"{self.username}:{self.password}"

    def require_line_credentials(self) -> None:
        missing = [n for n, v in (("YEMOT_USERNAME", self.username),
                                  ("YEMOT_PASSWORD", self.password)) if not v]
        if missing:
            raise SystemExit(
                "חסרים פרטי הקו: " + ", ".join(missing) +
                "\nהעתיקי את .env.example ל-.env ומלאי אותם."
            )


def load_config() -> Config:
    load_dotenv()
    data_dir = Path(os.environ.get("YEMOT_DATA_DIR") or (ROOT / "data"))
    data_dir.mkdir(parents=True, exist_ok=True)
    return Config(
        username=os.environ.get("YEMOT_USERNAME", "").strip(),
        password=os.environ.get("YEMOT_PASSWORD", "").strip(),
        path=os.environ.get("YEMOT_PATH", "ivr2:/1").strip(),
        asr_provider=os.environ.get("ASR_PROVIDER", "groq").strip().lower(),
        groq_api_key=os.environ.get("GROQ_API_KEY", "").strip(),
        openai_api_key=os.environ.get("OPENAI_API_KEY", "").strip(),
        local_asr_model=os.environ.get(
            "LOCAL_ASR_MODEL", "ivrit-ai/whisper-large-v3-turbo-ct2").strip(),
        data_dir=data_dir,
    )
