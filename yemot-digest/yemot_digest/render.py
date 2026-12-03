"""ציור הסיכום כשיחת צ'אט — דף HTML אחד, עובד בלי אינטרנט."""
from __future__ import annotations

import html
import json
from datetime import datetime
from pathlib import Path

KIND_STYLE = {
    "בשורה":  ("#1d4ed8", "#e8edfd"),
    "מזל טוב": ("#047857", "#e4f5ee"),
    "תורה":    ("#7c3aed", "#f0e9fd"),
    "בקשה":    ("#b45309", "#fdf0dc"),
    "מסחרי":   ("#6b7280", "#f0f1f3"),
    "טכני":    ("#9ca3af", "#f4f5f6"),
    "אחר":     ("#374151", "#eef0f2"),
}

_CSS = """
:root { --bg:#eceff3; --card:#fff; --ink:#15181d; --muted:#6b7280; --line:#dde1e8; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#14161a; --card:#1e2127; --ink:#eceef2; --muted:#9aa2af; --line:#2c313a; }
}
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font-size:16px;
  font-family:"Segoe UI",system-ui,-apple-system,"Helvetica Neue",Arial,sans-serif; }
.wrap { max-width:46rem; margin:0 auto; padding:1rem 1rem 4rem; }
header { position:sticky; top:0; z-index:5; background:var(--bg);
  padding:1rem 0 .75rem; border-bottom:1px solid var(--line); }
h1 { margin:0 0 .15rem; font-size:1.3rem; }
.sub { color:var(--muted); font-size:.85rem; }
.headline { background:var(--card); border:1px solid var(--line); border-radius:1rem;
  padding:1rem 1.15rem; margin:1.25rem 0 1.75rem;
  box-shadow:0 1px 3px rgba(0,0,0,.06); }
.headline h2 { margin:0 0 .6rem; font-size:.78rem; letter-spacing:.07em;
  color:var(--muted); font-weight:600; }
.headline ul { margin:0; padding-inline-start:1.1rem; line-height:1.65; }
.headline li::marker { color:var(--muted); }
.msg { display:flex; flex-direction:column; align-items:flex-start; margin-bottom:1rem; }
.bubble { background:var(--card); border:1px solid var(--line);
  border-radius:1.1rem .25rem 1.1rem 1.1rem; padding:.7rem .95rem;
  max-width:88%; box-shadow:0 1px 2px rgba(0,0,0,.05); }
.meta { display:flex; flex-wrap:wrap; gap:.5rem; align-items:center;
  font-size:.78rem; color:var(--muted); margin-bottom:.3rem; }
.who { font-weight:600; color:var(--ink); }
.dur { font-variant-numeric:tabular-nums; }
.tag { font-size:.7rem; padding:.1rem .45rem; border-radius:.4rem; font-weight:600; }
.gist { line-height:1.5; }
.detail { margin-top:.4rem; font-size:.88rem; color:var(--muted);
  border-inline-start:3px solid var(--line); padding-inline-start:.55rem; }
.reply { margin-top:.45rem; font-size:.78rem; font-weight:600; color:#b45309; }
details { margin-top:.5rem; }
summary { cursor:pointer; font-size:.78rem; color:var(--muted); }
summary:hover { color:var(--ink); }
.transcript { margin-top:.45rem; font-size:.88rem; line-height:1.7;
  color:var(--muted); white-space:pre-wrap; }
audio { margin-top:.5rem; width:min(17rem,100%); height:2rem; }
.empty { text-align:center; color:var(--muted); padding:3rem 1rem; }
footer { margin-top:2.5rem; text-align:center; color:var(--muted); font-size:.78rem; }
"""


def _bubble(msg: dict) -> str:
    fg, bg = KIND_STYLE.get(msg.get("kind", "אחר"), KIND_STYLE["אחר"])
    meta = []
    if msg.get("speaker"):
        meta.append(f'<span class="who">{html.escape(msg["speaker"])}</span>')
    elif msg.get("caller"):
        meta.append(f'<span class="who">{html.escape(msg["caller"])}</span>')
    else:
        meta.append('<span class="who">לא מזדהה</span>')
    if msg.get("when"):
        meta.append(f'<span>{html.escape(msg["when"])}</span>')
    if msg.get("duration"):
        meta.append(f'<span class="dur">{html.escape(msg["duration"])} דק׳</span>')
    kind = html.escape(msg.get("kind", "אחר"))
    meta.append(f'<span class="tag" style="color:{fg};background:{bg}">{kind}</span>')

    parts = [f'<div class="meta">{"".join(meta)}</div>',
             f'<div class="gist">{html.escape(msg.get("gist", ""))}</div>']
    if msg.get("detail"):
        parts.append(f'<div class="detail">{html.escape(msg["detail"])}</div>')
    if msg.get("needs_reply"):
        parts.append('<div class="reply">מבקשת תשובה</div>')
    if msg.get("transcript"):
        parts.append(
            '<details><summary>התמלול המלא</summary>'
            f'<div class="transcript">{html.escape(msg["transcript"])}</div></details>'
        )
    if msg.get("audio"):
        src = html.escape(msg["audio"], quote=True)
        parts.append(f'<audio controls preload="none" src="{src}"></audio>')
    return f'<div class="msg"><div class="bubble">{"".join(parts)}</div></div>'


def render(headline: list[str], messages: list[dict], *,
           title: str = "הקו המשפחתי", generated_at: datetime | None = None) -> str:
    stamp = (generated_at or datetime.now()).strftime("%d/%m/%Y %H:%M")
    count = len(messages)
    head_items = "".join(f"<li>{html.escape(line)}</li>" for line in headline)
    body = ("".join(_bubble(m) for m in messages) if messages
            else '<div class="empty">אין הודעות חדשות.</div>')
    return f"""<!DOCTYPE html>
<html lang="he" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} — {stamp}</title>
<style>{_CSS}</style></head>
<body><div class="wrap">
<header><h1>{html.escape(title)}</h1>
<div class="sub">{count} הודעות · עודכן {stamp}</div></header>
<section class="headline"><h2>בשורה התחתונה</h2><ul>{head_items}</ul></section>
{body}
<footer>נוצר אוטומטית מתוך ההודעות בקו. התמלול אוטומטי — שמות עשויים להיות שגויים.</footer>
</div></body></html>"""


def write(path: Path, headline: list[str], messages: list[dict], **kw) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(headline, messages, **kw), encoding="utf-8")
    path.with_suffix(".json").write_text(
        json.dumps({"headline": headline, "messages": messages},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    return path


_COMPARE_CSS = (
    ".cmp{background:var(--card);border:1px solid var(--line);border-radius:1rem;"
    "padding:1rem;margin-bottom:1.25rem}"
    ".cols{display:grid;grid-template-columns:1fr 1fr;gap:1rem;margin-top:.75rem}"
    "@media(max-width:40rem){.cols{grid-template-columns:1fr}}"
    ".col{border-inline-start:3px solid var(--line);padding-inline-start:.7rem}"
    ".col h3{margin:0 0 .4rem;font-size:.78rem;color:var(--muted);letter-spacing:.05em}"
    ".col p{margin:0;line-height:1.7;font-size:.95rem}"
)


def render_compare(rows: list[dict]) -> str:
    """דף השוואה בין שני מנועי תמלול, עם ההקלטה לצידם."""
    blocks = []
    for r in rows:
        blocks.append(
            '<div class="cmp"><div class="meta">'
            f'<span class="who" dir="ltr">{html.escape(r.get("name", ""))}</span>'
            f'<span class="dur">{html.escape(r.get("duration", ""))} דק׳</span></div>'
            + (f'<audio controls preload="none" '
               f'src="{html.escape(r["audio"], quote=True)}"></audio>'
               if r.get("audio") else "")
            + '<div class="cols">'
            f'<div class="col"><h3>מקומי (ivrit.ai)</h3>'
            f'<p>{html.escape(r.get("local", ""))}</p></div>'
            f'<div class="col"><h3>Groq (whisper-large-v3)</h3>'
            f'<p>{html.escape(r.get("groq", ""))}</p></div>'
            '</div></div>')
    return (f'<!DOCTYPE html><html lang="he" dir="rtl"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>השוואת תמלול</title><style>{_CSS}{_COMPARE_CSS}</style></head>'
            f'<body><div class="wrap"><header><h1>השוואת תמלול</h1>'
            f'<div class="sub">אותן הודעות, שני מנועים</div></header>'
            f'{"".join(blocks)}</div></body></html>')


def write_compare(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_compare(rows), encoding="utf-8")
    return path
