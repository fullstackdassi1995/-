"""קליינט ל-API של ימות המשיח (call2all).

ה-API מקבל טוקן בצורת "<מספר הקו>:<סיסמה>" בכל קריאה, ומחזיר JSON.
מבנה התשובה של GetIVR2Dir משתנה בין גרסאות ובין סוגי שלוחות, לכן
הפענוח כאן סובלני בכוונה — ואם משהו לא מתאים, `run.py probe` מדפיס
את ה-JSON הגולמי כדי שנראה בדיוק מה הקו מחזיר.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import requests

BASE_URL = "https://www.call2all.co.il/ym/api"
AUDIO_EXTS = (".wav", ".mp3", ".ogg", ".m4a")

# שמות השדות שראיתי בתשובות שונות — נבדקים לפי הסדר.
_NAME_KEYS = ("name", "fileName", "file_name", "path")
_SIZE_KEYS = ("fileSize", "size", "length")
_TIME_KEYS = ("mtime", "modified", "createDate", "create_date", "date", "time")
_CALLER_KEYS = ("phone", "callerId", "caller_id", "ani", "from", "did")


class YemotError(RuntimeError):
    pass


@dataclass
class RemoteFile:
    """קובץ אודיו אחד בשלוחה."""
    name: str
    path: str
    size: int | None = None
    recorded_at: datetime | None = None
    caller: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def stem(self) -> str:
        return self.name.rsplit(".", 1)[0]

    @property
    def uid(self) -> str:
        """מזהה יציב לקובץ, לצורך 'כבר טיפלנו בזה'."""
        return f"{self.path}|{self.size or ''}"


def _first(d: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for k in keys:
        if d.get(k) not in (None, ""):
            return d[k]
    return None


def _parse_time(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    # חותמת זמן יוניקס (שניות או מילישניות)
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
        n = float(value)
        if n > 1e11:
            n /= 1000.0
        try:
            return datetime.fromtimestamp(n, tz=timezone.utc).astimezone()
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%d/%m/%Y %H:%M:%S",
                "%d/%m/%Y %H:%M", "%Y%m%d%H%M%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


class YemotClient:
    def __init__(self, token: str, *, timeout: int = 60) -> None:
        self._token = token
        self._timeout = timeout
        self._session = requests.Session()
        self._session.headers["User-Agent"] = "yemot-digest/0.1"

    # ── קריאות גלם ────────────────────────────────────────────────────
    def call(self, action: str, **params: Any) -> dict[str, Any]:
        """קריאה שמחזירה JSON."""
        resp = self._session.post(
            f"{BASE_URL}/{action}",
            data={"token": self._token, **params},
            timeout=self._timeout,
        )
        resp.raise_for_status()
        try:
            payload = resp.json()
        except ValueError as exc:
            raise YemotError(
                f"{action}: התשובה אינה JSON. 200 תווים ראשונים: {resp.text[:200]!r}"
            ) from exc
        self._raise_on_error(action, payload)
        return payload

    def call_binary(self, action: str, **params: Any) -> bytes:
        """קריאה שמחזירה קובץ."""
        resp = self._session.post(
            f"{BASE_URL}/{action}",
            data={"token": self._token, **params},
            timeout=self._timeout,
        )
        resp.raise_for_status()
        ctype = resp.headers.get("Content-Type", "")
        if "json" in ctype or resp.content[:1] == b"{":
            try:
                self._raise_on_error(action, resp.json())
            except ValueError:
                pass
        if not resp.content:
            raise YemotError(f"{action}: התקבל קובץ ריק עבור {params}")
        return resp.content

    @staticmethod
    def _raise_on_error(action: str, payload: Any) -> None:
        if not isinstance(payload, dict):
            return
        status = payload.get("responseStatus") or payload.get("status")
        if status is not None and str(status).upper() not in ("OK", "1", "TRUE", "SUCCESS"):
            msg = payload.get("message") or payload.get("responseMessage") or payload
            raise YemotError(f"{action} נכשל: {msg}")

    # ── רשימת קבצים ───────────────────────────────────────────────────
    def list_dir_raw(self, path: str) -> dict[str, Any]:
        return self.call("GetIVR2Dir", path=path)

    def list_audio(self, path: str) -> list[RemoteFile]:
        payload = self.list_dir_raw(path)
        entries = self._extract_entries(payload)
        files: list[RemoteFile] = []
        for entry in entries:
            if isinstance(entry, str):
                entry = {"name": entry}
            if not isinstance(entry, dict):
                continue
            name = _first(entry, _NAME_KEYS)
            if not name:
                continue
            name = str(name).rstrip("/").rsplit("/", 1)[-1]
            if not name.lower().endswith(AUDIO_EXTS):
                continue
            size = _first(entry, _SIZE_KEYS)
            files.append(RemoteFile(
                name=name,
                path=f"{path.rstrip('/')}/{name}",
                size=int(size) if str(size or "").isdigit() else None,
                recorded_at=_parse_time(_first(entry, _TIME_KEYS)),
                caller=(str(_first(entry, _CALLER_KEYS)) or None)
                if _first(entry, _CALLER_KEYS) else None,
                raw=entry,
            ))
        files.sort(key=lambda f: (f.recorded_at or datetime.min, _natural(f.name)))
        return files

    @staticmethod
    def _extract_entries(payload: dict[str, Any]) -> list[Any]:
        for key in ("files", "data", "entries", "items", "dir", "list"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
            if isinstance(value, dict):
                return list(value.values())
        # מפל אחרון: הרשימה הראשונה שנמצאת בתשובה
        for value in payload.values():
            if isinstance(value, list) and value:
                return value
        return []

    # ── הורדה ─────────────────────────────────────────────────────────
    def download(self, path: str) -> bytes:
        return self.call_binary("DownloadFile", path=path)

    def try_download_text(self, path: str) -> str | None:
        """לקריאת קובץ .ini נלווה, אם קיים. שתיקה בכשלון."""
        try:
            return self.download(path).decode("utf-8", errors="replace")
        except (requests.RequestException, YemotError):
            return None


def parse_ini(text: str) -> dict[str, str]:
    """קובצי ה-ini של ימות הם key=value פשוטים, לפעמים עם כותרת [section]."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith((";", "#", "[")):
            continue
        key, sep, value = line.partition("=")
        if sep:
            out[key.strip()] = value.strip()
    return out


def _natural(name: str) -> tuple[Any, ...]:
    return tuple(int(p) if p.isdigit() else p for p in re.split(r"(\d+)", name))
