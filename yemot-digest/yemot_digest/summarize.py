"""הפיכת תמלולים לשיחת צ'אט: שורה אחת לכל הודעה, והנקודה בלבד."""
from __future__ import annotations

from typing import Literal

import anthropic
from pydantic import BaseModel, Field

MODEL = "claude-opus-5-5"

Kind = Literal["בשורה", "מזל טוב", "תורה", "בקשה", "מסחרי", "טכני", "אחר"]

SYSTEM = """\
את מסכמת הודעות שהושארו בקו טלפוני משפחתי. התמלולים מגיעים ממערכת תמלול
אוטומטית של אודיו טלפוני, ולכן יש בהם שגיאות — במיוחד בשמות פרטיים. אל תתקני
שמות שאת לא בטוחה בהם, ואל תמציאי שם שלא נאמר.

המטרה היחידה שלך: שהקוראת תדע מה נאמר בלי להקשיב.

לכל הודעה החזירי:
- gist: שורה אחת, עד 90 תווים, שבה **הנקודה בלבד**. המסרים בקו הזה כמעט תמיד
  נמצאים בסוף ההודעה, אחרי הקדמות ארוכות. דלגי על פתיחות ("שלום לכולן",
  "אני מתנצלת שאני מטריחה"), על דברי מסגרת ועל חזרות, וקחי את המסר.
  כתבי עובדה, לא תיאור. "נולדה בת לרחלי, ברית ביום שלישי" — ולא
  "המתקשרת מספרת על שמחה במשפחה".
- speaker: מי מדברת, אם היא מזדהה. אם לא — מחרוזת ריקה.
- kind: סוג ההודעה.
- detail: רק אם יש פרט מעשי שהקוראת תצטרך — תאריך, שעה, מקום, מספר טלפון,
  סכום. אחרת מחרוזת ריקה. אל תחזרי כאן על ה-gist.
- needs_reply: true רק אם ההודעה מבקשת משהו מהמאזינה בפועל.

headline: 2-4 שורות על כל המקבץ, בסדר חשיבות — בשורות ראשונות, שאר הדברים
אחריהן. אחדי הודעות מזל טוב חוזרות לשורה אחת ("5 הודעות מזל טוב לרחלי").
אם לא היה כלום מלבד ברכות, אמרי את זה בפשטות.

אם תמלול ריק או בלתי מובן, כתבי ב-gist "לא ניתן לפענח" ו-kind "טכני".
אל תוסיפי שבחים, מוסר השכל או עצות."""


class MessageSummary(BaseModel):
    index: int = Field(description="מספר ההודעה כפי שנמסר בקלט")
    gist: str = Field(description="שורה אחת, הנקודה בלבד")
    speaker: str = Field(default="", description="שם המדברת, או ריק")
    kind: Kind = Field(default="אחר")
    detail: str = Field(default="", description="פרט מעשי, או ריק")
    needs_reply: bool = Field(default=False)


class Digest(BaseModel):
    headline: list[str] = Field(description="2-4 שורות סיכום לכל המקבץ")
    messages: list[MessageSummary]


def summarize(transcripts: list[dict], *, client: anthropic.Anthropic | None = None,
              model: str = MODEL) -> Digest:
    """transcripts: [{'index': int, 'when': str, 'caller': str, 'text': str}, ...]"""
    if not transcripts:
        return Digest(headline=["לא נמצאו הודעות חדשות."], messages=[])

    client = client or anthropic.Anthropic()
    blocks = []
    for item in transcripts:
        head = f"### הודעה {item['index']}"
        meta = " · ".join(filter(None, [item.get("when", ""), item.get("caller", "")]))
        blocks.append(f"{head}\n{meta}\n{item['text'] or '(תמלול ריק)'}")
    user = "\n\n".join(blocks)

    response = client.beta.messages.parse(
        model=model,
        max_tokens=16000,
        system=SYSTEM,
        messages=[{"role": "user", "content": user}],
        output_format=Digest,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if response.stop_reason == "refusal":
        raise RuntimeError(f"הבקשה נדחתה: {response.stop_details}")
    digest = response.parsed_output
    if digest is None:
        raise RuntimeError("לא התקבל סיכום תקין מהמודל")
    return digest
