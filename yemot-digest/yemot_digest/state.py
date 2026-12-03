"""זיכרון של 'מה כבר תומלל', כדי לא לשלם פעמיים על אותה הודעה."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class State:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._data: dict[str, Any] = {"processed": {}}
        if path.exists():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and isinstance(loaded.get("processed"), dict):
                    self._data = loaded
            except (json.JSONDecodeError, OSError):
                pass  # קובץ פגום — מתחילים מחדש ולא מפילים את הריצה

    def seen(self, uid: str) -> bool:
        return uid in self._data["processed"]

    def get(self, uid: str) -> dict[str, Any] | None:
        return self._data["processed"].get(uid)

    def records(self) -> list[dict[str, Any]]:
        """כל התמלולים השמורים, מהמוקדם למאוחר."""
        items = list(self._data["processed"].values())
        items.sort(key=lambda r: r.get("when", ""))
        return items

    def remember(self, uid: str, record: dict[str, Any]) -> None:
        self._data["processed"][uid] = record

    def save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(self._path)
