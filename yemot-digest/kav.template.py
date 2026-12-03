#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
קו משפחתי — הורדה, תמלול וסיכום של הודעות מימות המשיח.
קובץ אחד, עומד בפני עצמו. אין צורך בשום קובץ אחר מהפרויקט.

════════════════════════════════════════════════════════════════════════
קלוד — ההוראות אליך. קרא את כל הסעיף הזה לפני שאתה מריץ משהו.
════════════════════════════════════════════════════════════════════════

המטרה: שהמשתמשת תדע מה נאמר בהודעות בקו המשפחתי שלה בלי להקשיב להן.

שלב 0 — תלויות. ודא שיש ffmpeg (`ffmpeg -version`). אם אין, ב-Windows:
        `winget install Gyan.FFmpeg`. ואז `pip install requests`.
        לתמלול מקומי (מומלץ, בלי מפתחות ובלי להעלות הקלטות לאף אחד):
        `pip install faster-whisper`. ההורדה הראשונה של המודל ~1.5GB.

שלב 1 — `python kav.py probe`
        מדפיס את ה-JSON הגולמי שהקו מחזיר. מבנה התשובה של GetIVR2Dir
        משתנה בין סוגי שלוחות, ולא נבדק מול קו אמיתי. אם probe לא מוצא
        קבצים: נסה נתיבים אחרים (`--path ivr2:/2` וכן הלאה), והשווה את
        שמות השדות בפלט לרשימות _NAME_KEYS/_TIME_KEYS בקוד. תקן אותן
        בהתאם — זה החלק היחיד שסביר שידרוש התאמה.

שלב 2 — `python kav.py fetch`
        מוריד כל הודעה, ממיר ל-mp3, מתמלל, וכותב transcripts.json.
        מתמלל רק מה שלא תומלל קודם, אז אפשר להריץ שוב בלי לשלם פעמיים.

שלב 3 — אתה מסכם. קרא את transcripts.json, והפק digest.json במבנה:
        {
          "headline": ["שורה", "שורה"],
          "messages": [
            {"index": 1, "gist": "...", "speaker": "", "kind": "בשורה",
             "detail": "", "needs_reply": false}
          ]
        }
        ההנחיה המלאה לסיכום נמצאת למטה בקבוע SUMMARY_BRIEF. קרא אותה
        והיצמד אליה — במיוחד לכלל שהמסר נמצא בסוף ההודעה, אחרי ההקדמות.
        index חייב להתאים ל-index שב-transcripts.json.

שלב 4 — `python kav.py render`
        מצייר את digest.html ופותח אותו. זה מה שהמשתמשת רואה.

אל תעלה את הקובץ הזה, את transcripts.json או את תיקיית data לשום מקום —
הם מכילים סיסמת קו והקלטות פרטיות של משפחה.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import subprocess
import sys
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

try:
    import requests
except ImportError:
    sys.exit("חסר: pip install requests")

# ═══════════════════════════════════════════════════════════════════════
# הגדרות — פרטי הקו
# ═══════════════════════════════════════════════════════════════════════
YEMOT_USERNAME = ""  # מספר הקו
YEMOT_PASSWORD = ""  # סיסמת הניהול
YEMOT_PATH = "ivr2:/1"      # השלוחה שבה ההודעות. probe יגיד אם זו לא הנכונה.

# תמלול: "local" = על המחשב, בלי מפתח ובלי להעלות הקלטות.
#         "groq"  = מהיר וזול, דורש מפתח, מעלה את האודיו לשרת חיצוני.
ASR_PROVIDER = "local"
GROQ_API_KEY = ""
LOCAL_ASR_MODEL = "ivrit-ai/whisper-large-v3-turbo-ct2"   # מודל מאומן לעברית

BASE_URL = "https://www.call2all.co.il/ym/api"
HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
AUDIO = DATA / "audio"
TRANSCRIPTS = HERE / "transcripts.json"
DIGEST_IN = HERE / "digest.json"
DIGEST_OUT = HERE / "digest.html"

# ═══════════════════════════════════════════════════════════════════════
# ההנחיה לסיכום — קלוד, זה מה שאתה מיישם בשלב 3
# ═══════════════════════════════════════════════════════════════════════
SUMMARY_BRIEF = """\
אתה מסכם הודעות שהושארו בקו טלפוני משפחתי. התמלולים מגיעים ממערכת תמלול
אוטומטית של אודיו טלפוני ולכן יש בהם שגיאות, במיוחד בשמות פרטיים. אל תתקן
שם שאתה לא בטוח בו, ואל תמציא שם שלא נאמר.

המטרה היחידה: שהקוראת תדע מה נאמר בלי להקשיב.

לכל הודעה:
- gist: שורה אחת, עד 90 תווים, הנקודה בלבד. בקו הזה המסר כמעט תמיד נמצא
  בסוף ההודעה, אחרי הקדמות ארוכות. דלג על פתיחות ("שלום לכולן", "אני
  מתנצלת שאני מטריחה"), על דברי מסגרת ועל חזרות, וקח את המסר.
  כתוב עובדה, לא תיאור: "נולדה בת לרחלי, ברית ביום שלישי" —
  ולא "המתקשרת מספרת על שמחה במשפחה".
- speaker: מי מדברת, אם היא מזדהה. אחרת מחרוזת ריקה.
- kind: אחד מ: בשורה / מזל טוב / תורה / בקשה / מסחרי / טכני / אחר.
- detail: רק פרט מעשי שהקוראת תצטרך — תאריך, שעה, מקום, טלפון, סכום.
  אחרת ריק. אל תחזור כאן על ה-gist.
- needs_reply: true רק אם ההודעה מבקשת משהו מהמאזינה בפועל.

headline: 2-4 שורות על כל המקבץ, בסדר חשיבות. בשורות קודמות לשאר. אחד
הודעות מזל טוב חוזרות לשורה אחת ("6 הודעות מזל טוב לרחלי"). אם לא היה
כלום מלבד ברכות, אמור את זה בפשטות.

תמלול ריק או בלתי מובן: gist = "לא ניתן לפענח", kind = "טכני".
בלי שבחים, בלי מוסר השכל, בלי עצות."""

_NAME_KEYS = ("name", "fileName", "file_name", "path")
_SIZE_KEYS = ("fileSize", "size", "length")
_TIME_KEYS = ("mtime", "modified", "createDate", "create_date", "date", "time")
_CALLER_KEYS = ("phone", "callerId", "caller_id", "ani", "from", "did")
AUDIO_EXTS = (".wav", ".mp3", ".ogg", ".m4a")


# ═══════════════════════════════════════════════════════════════════════
# קליינט ימות
# ═══════════════════════════════════════════════════════════════════════
def _token() -> str:
    return f"{YEMOT_USERNAME}:{YEMOT_PASSWORD}"


def _post(action: str, **params):
    return requests.post(f"{BASE_URL}/{action}",
                         data={"token": _token(), **params}, timeout=120)


def api(action: str, **params) -> dict:
    resp = _post(action, **params)
    resp.raise_for_status()
    try:
        payload = resp.json()
    except ValueError:
        sys.exit(f"{action}: התשובה אינה JSON.\n{resp.text[:300]}")
    status = payload.get("responseStatus") or payload.get("status")
    if status is not None and str(status).upper() not in ("OK", "1", "TRUE", "SUCCESS"):
        sys.exit(f"{action} נכשל: {payload.get('message') or payload}")
    return payload


def download(path: str) -> bytes:
    resp = _post("DownloadFile", path=path)
    resp.raise_for_status()
    if resp.content[:1] == b"{":
        sys.exit(f"הורדת {path} נכשלה: {resp.text[:200]}")
    return resp.content


def _first(d: dict, keys):
    for k in keys:
        if d.get(k) not in (None, ""):
            return d[k]
    return None


def _parse_time(value):
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
        n = float(value)
        if n > 1e11:
            n /= 1000.0
        try:
            return datetime.fromtimestamp(n, tz=timezone.utc).astimezone()
        except (OverflowError, OSError, ValueError):
            return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%d/%m/%Y %H:%M:%S",
                "%d/%m/%Y %H:%M", "%Y%m%d%H%M%S"):
        try:
            return datetime.strptime(str(value).strip(), fmt)
        except ValueError:
            continue
    return None


def _entries(payload: dict) -> list:
    for key in ("files", "data", "entries", "items", "dir", "list"):
        value = payload.get(key)
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            return list(value.values())
    for value in payload.values():
        if isinstance(value, list) and value:
            return value
    return []


def list_audio(path: str) -> list[dict]:
    out = []
    for entry in _entries(api("GetIVR2Dir", path=path)):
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
        when = _parse_time(_first(entry, _TIME_KEYS))
        caller = _first(entry, _CALLER_KEYS)
        out.append({
            "name": name,
            "path": f"{path.rstrip('/')}/{name}",
            "size": int(size) if str(size or "").isdigit() else None,
            "when": when.isoformat(timespec="seconds") if when else "",
            "caller": str(caller) if caller else "",
        })
    out.sort(key=lambda f: (f["when"], _natural(f["name"])))
    return out


def _natural(name: str):
    return tuple(int(p) if p.isdigit() else p for p in re.split(r"(\d+)", name))


# ═══════════════════════════════════════════════════════════════════════
# אודיו ותמלול
# ═══════════════════════════════════════════════════════════════════════
def to_mp3(src: Path, dst: Path) -> Path:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        sys.exit("ffmpeg לא מותקן. ב-Windows:  winget install Gyan.FFmpeg")
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(src),
                    "-ac", "1", "-ar", "16000", "-b:a", "32k", str(dst)], check=True)
    return dst


def duration(src: Path) -> str:
    probe = shutil.which("ffprobe")
    if not probe:
        return ""
    try:
        out = subprocess.run([probe, "-v", "error", "-show_entries",
                              "format=duration", "-of", "default=nw=1:nk=1", str(src)],
                             check=True, capture_output=True, text=True).stdout.strip()
        total = int(round(float(out)))
        return f"{total // 60}:{total % 60:02d}"
    except (subprocess.CalledProcessError, ValueError):
        return ""


PROMPT_HE = ("הודעה קולית בעברית. אפשריים: מזל טוב, בשורה, ברית, בר מצווה, "
             "אירוסין, רפואה שלמה, בעזרת השם, תהילים, שבת, ישיבה, שמחה.")
_MODEL_CACHE: dict = {}


def transcribe(mp3: Path) -> str:
    if ASR_PROVIDER == "groq":
        if not GROQ_API_KEY:
            sys.exit("ASR_PROVIDER='groq' אבל GROQ_API_KEY ריק.")
        with mp3.open("rb") as fh:
            resp = requests.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
                files={"file": (mp3.name, fh, "audio/mpeg")},
                data={"model": "whisper-large-v3", "language": "he",
                      "prompt": PROMPT_HE, "temperature": "0"},
                timeout=300)
        if resp.status_code >= 400:
            sys.exit(f"תמלול נכשל ({resp.status_code}): {resp.text[:300]}")
        return (resp.json().get("text") or "").strip()

    try:
        from faster_whisper import WhisperModel
    except ImportError:
        sys.exit("לתמלול מקומי:  pip install faster-whisper")
    model = _MODEL_CACHE.get("m")
    if model is None:
        print("    (טוען מודל תמלול — בפעם הראשונה זו הורדה גדולה)", flush=True)
        model = WhisperModel(LOCAL_ASR_MODEL, device="auto", compute_type="int8")
        _MODEL_CACHE["m"] = model
    segments, _ = model.transcribe(str(mp3), language="he",
                                   initial_prompt=PROMPT_HE, vad_filter=True)
    return " ".join(s.text.strip() for s in segments).strip()


# ═══════════════════════════════════════════════════════════════════════
# פקודות
# ═══════════════════════════════════════════════════════════════════════
def cmd_probe(args) -> int:
    path = args.path or YEMOT_PATH
    print(f"נתיב: {path}\n")
    print(json.dumps(api("GetIVR2Dir", path=path), ensure_ascii=False, indent=2)[:4000])
    files = list_audio(path)
    print(f"\nזוהו {len(files)} קבצי אודיו:")
    for f in files[:40]:
        print(f"  {f['name']:<16} {f['when'][:16] or '—':<18} {f['size'] or '?':>9} bytes")
    if not files:
        print("\nאם יש הודעות בשלוחה אבל לא זוהו — השווה את שמות השדות למעלה\n"
              "לרשימות _NAME_KEYS/_TIME_KEYS בקוד, ונסה --path אחר.")
    return 0


def _load(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return default


def cmd_fetch(args) -> int:
    path = args.path or YEMOT_PATH
    files = list_audio(path)
    if not files:
        print(f"לא נמצאו קבצי אודיו ב-{path}. הרץ: python kav.py probe")
        return 1

    existing = {r["uid"]: r for r in _load(TRANSCRIPTS, [])}
    todo = [f for f in files if args.all or f"{f['path']}|{f['size']}" not in existing]
    if args.limit:
        todo = todo[-args.limit:]
    print(f"{len(files)} קבצים בשלוחה, {len(todo)} לתמלול.")

    for i, f in enumerate(todo, 1):
        print(f"  [{i}/{len(todo)}] {f['name']} … ", end="", flush=True)
        raw = DATA / "raw" / f["name"]
        raw.parent.mkdir(parents=True, exist_ok=True)
        try:
            raw.write_bytes(download(f["path"]))
        except requests.RequestException as exc:
            print(f"הורדה נכשלה: {exc}")
            continue
        mp3 = to_mp3(raw, AUDIO / f"{f['name'].rsplit('.', 1)[0]}.mp3")
        raw.unlink(missing_ok=True)
        text = transcribe(mp3)
        existing[f"{f['path']}|{f['size']}"] = {
            "uid": f"{f['path']}|{f['size']}",
            "when": f["when"] or datetime.now().isoformat(timespec="seconds"),
            "caller": f["caller"],
            "duration": duration(mp3),
            "transcript": text,
            "audio": f"data/audio/{mp3.name}",
        }
        records = sorted(existing.values(), key=lambda r: r["when"])
        for n, r in enumerate(records, 1):
            r["index"] = n
        TRANSCRIPTS.write_text(json.dumps(records, ensure_ascii=False, indent=2),
                               encoding="utf-8")
        print(f"{len(text)} תווים")

    print(f"\nנכתב: {TRANSCRIPTS}")
    print("קלוד — עכשיו שלב 3: קרא את הקובץ, יישם את SUMMARY_BRIEF,\n"
          "כתוב digest.json, ואז הרץ: python kav.py render")
    return 0


def cmd_render(args) -> int:
    records = _load(TRANSCRIPTS, [])
    if not records:
        print("אין transcripts.json. הרץ קודם: python kav.py fetch")
        return 1
    digest = _load(DIGEST_IN, None)
    if digest is None:
        print(f"אין {DIGEST_IN.name}. קלוד צריך לכתוב אותו קודם (שלב 3).")
        return 1

    by_index = {m.get("index"): m for m in digest.get("messages", [])}
    messages = []
    for r in records:
        s = by_index.get(r.get("index"), {})
        messages.append({
            "when": _short(r.get("when", "")),
            "caller": r.get("caller", ""),
            "duration": r.get("duration", ""),
            "speaker": s.get("speaker", ""),
            "kind": s.get("kind", "אחר"),
            "gist": s.get("gist") or (r.get("transcript", "")[:90] or "—"),
            "detail": s.get("detail", ""),
            "needs_reply": bool(s.get("needs_reply")),
            "transcript": r.get("transcript", ""),
            "audio": r.get("audio", ""),
        })
    DIGEST_OUT.write_text(
        _html(digest.get("headline", []), messages), encoding="utf-8")
    print(f"נוצר: {DIGEST_OUT}")
    if not args.no_open:
        webbrowser.open(DIGEST_OUT.as_uri())
    return 0


def _short(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m %H:%M")
    except ValueError:
        return iso[:16]


# ═══════════════════════════════════════════════════════════════════════
# דף הצ'אט
# ═══════════════════════════════════════════════════════════════════════
KIND_STYLE = {
    "בשורה": ("#1d4ed8", "#e8edfd"), "מזל טוב": ("#047857", "#e4f5ee"),
    "תורה": ("#7c3aed", "#f0e9fd"), "בקשה": ("#b45309", "#fdf0dc"),
    "מסחרי": ("#6b7280", "#f0f1f3"), "טכני": ("#9ca3af", "#f4f5f6"),
    "אחר": ("#374151", "#eef0f2"),
}

CSS = """
:root{--bg:#eceff3;--card:#fff;--ink:#15181d;--muted:#6b7280;--line:#dde1e8}
@media(prefers-color-scheme:dark){:root{--bg:#14161a;--card:#1e2127;--ink:#eceef2;--muted:#9aa2af;--line:#2c313a}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-size:16px;
font-family:"Segoe UI",system-ui,-apple-system,Arial,sans-serif}
.wrap{max-width:46rem;margin:0 auto;padding:1rem 1rem 4rem}
header{position:sticky;top:0;z-index:5;background:var(--bg);padding:1rem 0 .75rem;
border-bottom:1px solid var(--line)}
h1{margin:0 0 .15rem;font-size:1.3rem}.sub{color:var(--muted);font-size:.85rem}
.headline{background:var(--card);border:1px solid var(--line);border-radius:1rem;
padding:1rem 1.15rem;margin:1.25rem 0 1.75rem;box-shadow:0 1px 3px rgba(0,0,0,.06)}
.headline h2{margin:0 0 .6rem;font-size:.78rem;letter-spacing:.07em;color:var(--muted);font-weight:600}
.headline ul{margin:0;padding-inline-start:1.1rem;line-height:1.65}
.headline li::marker{color:var(--muted)}
.msg{display:flex;flex-direction:column;align-items:flex-start;margin-bottom:1rem}
.bubble{background:var(--card);border:1px solid var(--line);
border-radius:1.1rem .25rem 1.1rem 1.1rem;padding:.7rem .95rem;max-width:88%;
box-shadow:0 1px 2px rgba(0,0,0,.05)}
.meta{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center;font-size:.78rem;
color:var(--muted);margin-bottom:.3rem}
.who{font-weight:600;color:var(--ink)}.dur{font-variant-numeric:tabular-nums}
.tag{font-size:.7rem;padding:.1rem .45rem;border-radius:.4rem;font-weight:600}
.gist{line-height:1.5}
.detail{margin-top:.4rem;font-size:.88rem;color:var(--muted);
border-inline-start:3px solid var(--line);padding-inline-start:.55rem}
.reply{margin-top:.45rem;font-size:.78rem;font-weight:600;color:#b45309}
details{margin-top:.5rem}summary{cursor:pointer;font-size:.78rem;color:var(--muted)}
summary:hover{color:var(--ink)}
.transcript{margin-top:.45rem;font-size:.88rem;line-height:1.7;color:var(--muted);white-space:pre-wrap}
audio{margin-top:.5rem;width:min(17rem,100%);height:2rem}
.empty{text-align:center;color:var(--muted);padding:3rem 1rem}
footer{margin-top:2.5rem;text-align:center;color:var(--muted);font-size:.78rem}
"""


def _bubble(m: dict) -> str:
    fg, bg = KIND_STYLE.get(m.get("kind", "אחר"), KIND_STYLE["אחר"])
    who = m.get("speaker") or m.get("caller") or "לא מזדהה"
    meta = [f'<span class="who">{html.escape(who)}</span>']
    if m.get("when"):
        meta.append(f'<span>{html.escape(m["when"])}</span>')
    if m.get("duration"):
        meta.append(f'<span class="dur">{html.escape(m["duration"])} דק׳</span>')
    meta.append(f'<span class="tag" style="color:{fg};background:{bg}">'
                f'{html.escape(m.get("kind", "אחר"))}</span>')
    parts = [f'<div class="meta">{"".join(meta)}</div>',
             f'<div class="gist">{html.escape(m.get("gist", ""))}</div>']
    if m.get("detail"):
        parts.append(f'<div class="detail">{html.escape(m["detail"])}</div>')
    if m.get("needs_reply"):
        parts.append('<div class="reply">מבקשת תשובה</div>')
    if m.get("transcript"):
        parts.append('<details><summary>התמלול המלא</summary>'
                     f'<div class="transcript">{html.escape(m["transcript"])}</div></details>')
    if m.get("audio"):
        parts.append(f'<audio controls preload="none" '
                     f'src="{html.escape(m["audio"], quote=True)}"></audio>')
    return f'<div class="msg"><div class="bubble">{"".join(parts)}</div></div>'


def _html(headline: list, messages: list) -> str:
    stamp = datetime.now().strftime("%d/%m/%Y %H:%M")
    items = "".join(f"<li>{html.escape(str(x))}</li>" for x in headline)
    body = ("".join(_bubble(m) for m in messages) if messages
            else '<div class="empty">אין הודעות.</div>')
    return (f'<!DOCTYPE html><html lang="he" dir="rtl"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>הקו המשפחתי — {stamp}</title><style>{CSS}</style></head><body>'
            f'<div class="wrap"><header><h1>הקו המשפחתי</h1>'
            f'<div class="sub">{len(messages)} הודעות · עודכן {stamp}</div></header>'
            f'<section class="headline"><h2>בשורה התחתונה</h2><ul>{items}</ul></section>'
            f'{body}<footer>התמלול אוטומטי — שמות עשויים להיות שגויים.</footer>'
            f'</div></body></html>')


def main() -> int:
    ap = argparse.ArgumentParser(
        description="קו משפחתי — תמלול וסיכום הודעות",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("probe", help="מה יש בשלוחה")
    p.add_argument("--path"); p.set_defaults(func=cmd_probe)
    p = sub.add_parser("fetch", help="הורדה ותמלול")
    p.add_argument("--path"); p.add_argument("--limit", type=int)
    p.add_argument("--all", action="store_true"); p.set_defaults(func=cmd_fetch)
    p = sub.add_parser("render", help="ציור הדף מ-digest.json")
    p.add_argument("--no-open", action="store_true"); p.set_defaults(func=cmd_render)
    args = ap.parse_args()
    try:
        return args.func(args)
    except requests.RequestException as exc:
        print(f"\nהחיבור לקו נכשל: {exc}\n"
              "בדוק חיבור לאינטרנט, ושפרטי הקו בראש הקובץ נכונים.",
              file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nהופסק.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
