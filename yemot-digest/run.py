#!/usr/bin/env python3
"""הורדה, תמלול וסיכום של הודעות מקו ימות המשיח.

    python run.py probe      # מה בכלל יש בשלוחה — להרצה ראשונה
    python run.py fetch      # הורדה + תמלול + סיכום + דף צ'אט
    python run.py render     # ציור הדף מחדש מהתמלולים השמורים, בלי עלות
"""
from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from datetime import datetime
from pathlib import Path

from yemot_digest import render as render_mod
from yemot_digest import transcribe as asr
from yemot_digest.config import load_config
from yemot_digest.state import State
from yemot_digest.summarize import summarize
from yemot_digest.yemot import YemotClient, YemotError, parse_ini


def _fmt_duration(seconds: float | None) -> str:
    if not seconds:
        return ""
    total = int(round(seconds))
    return f"{total // 60}:{total % 60:02d}"


def cmd_probe(args: argparse.Namespace) -> int:
    """מדפיס את התשובה הגולמית של הקו. כך מוודאים נתיב ומבנה שדות."""
    cfg = load_config()
    cfg.require_line_credentials()
    client = YemotClient(cfg.token)
    path = args.path or cfg.path
    print(f"נתיב: {path}\n")
    try:
        raw = client.list_dir_raw(path)
    except YemotError as exc:
        print(f"שגיאה: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(raw, ensure_ascii=False, indent=2)[:4000])
    files = client.list_audio(path)
    print(f"\nזוהו {len(files)} קבצי אודיו:")
    for f in files[:40]:
        when = f.recorded_at.strftime("%d/%m %H:%M") if f.recorded_at else "—"
        print(f"  {f.name:<16} {when:<12} {f.size or '?':>9} bytes")
    return 0


def cmd_fetch(args: argparse.Namespace) -> int:
    cfg = load_config()
    cfg.require_line_credentials()
    client = YemotClient(cfg.token)
    state = State(cfg.data_dir / "state.json")
    audio_dir = cfg.data_dir / "audio"
    path = args.path or cfg.path

    try:
        files = client.list_audio(path)
    except YemotError as exc:
        print(f"שגיאה בקריאת השלוחה: {exc}", file=sys.stderr)
        return 1
    if not files:
        print(f"לא נמצאו קבצי אודיו ב-{path}. נסי: python run.py probe")
        return 1

    pending = [f for f in files if args.all or not state.seen(f.uid)]
    if args.limit:
        pending = pending[-args.limit:]
    print(f"{len(files)} קבצים בשלוחה, {len(pending)} חדשים לתמלול.")

    for i, rf in enumerate(pending, 1):
        print(f"  [{i}/{len(pending)}] {rf.name} … ", end="", flush=True)
        try:
            raw_bytes = client.download(rf.path)
        except (YemotError, OSError) as exc:
            print(f"הורדה נכשלה: {exc}")
            continue

        tmp = cfg.data_dir / "raw" / rf.name
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(raw_bytes)
        mp3 = audio_dir / f"{rf.stem}.mp3"
        try:
            asr.to_mp3(tmp, mp3)
        except Exception as exc:  # ffmpeg חסר או קובץ פגום
            print(f"המרה נכשלה: {exc}")
            continue

        try:
            text = asr.transcribe(mp3, provider=cfg.asr_provider,
                                  groq_key=cfg.groq_api_key,
                                  openai_key=cfg.openai_api_key,
                                  local_model=cfg.local_asr_model)
        except asr.TranscriptionError as exc:
            print(f"תמלול נכשל: {exc}")
            continue

        # מטא-דאטה מקובץ ה-ini הנלווה, אם הקו שומר כזה
        meta = {}
        side = client.try_download_text(f"{path.rstrip('/')}/{rf.stem}.ini")
        if side:
            meta = parse_ini(side)

        state.remember(rf.uid, {
            "name": rf.name,
            "when": (rf.recorded_at or datetime.now()).isoformat(timespec="seconds"),
            "caller": rf.caller or meta.get("phone") or meta.get("callerId") or "",
            "duration": _fmt_duration(asr.duration_seconds(mp3)),
            "transcript": text,
            "audio": f"audio/{mp3.name}",
        })
        state.save()
        tmp.unlink(missing_ok=True)
        print(f"{len(text)} תווים")

    return _build_page(cfg, state, open_browser=not args.no_open)


def cmd_compare(args: argparse.Namespace) -> int:
    """אותן הודעות בשני מנועי התמלול, זה מול זה — כדי להחליט לפי עובדות."""
    cfg = load_config()
    cfg.require_line_credentials()
    client = YemotClient(cfg.token)
    path = args.path or cfg.path
    try:
        files = client.list_audio(path)
    except YemotError as exc:
        print(f"שגיאה בקריאת השלוחה: {exc}", file=sys.stderr)
        return 1
    if not files:
        print(f"לא נמצאו קבצי אודיו ב-{path}. נסי: python run.py probe")
        return 1

    picked = files[-args.limit:]
    print(f"משווה {len(picked)} הודעות: מקומי מול Groq.\n")
    rows = []
    for i, rf in enumerate(picked, 1):
        print(f"[{i}/{len(picked)}] {rf.name}")
        mp3 = cfg.data_dir / "audio" / f"{rf.stem}.mp3"
        if not mp3.exists():
            raw = cfg.data_dir / "raw" / rf.name
            raw.parent.mkdir(parents=True, exist_ok=True)
            raw.write_bytes(client.download(rf.path))
            asr.to_mp3(raw, mp3)
            raw.unlink(missing_ok=True)

        texts = {}
        for provider in ("local", "groq"):
            print(f"  {provider} … ", end="", flush=True)
            try:
                texts[provider] = asr.transcribe(
                    mp3, provider=provider, groq_key=cfg.groq_api_key,
                    openai_key=cfg.openai_api_key, local_model=cfg.local_asr_model)
                print(f"{len(texts[provider])} תווים")
            except asr.TranscriptionError as exc:
                texts[provider] = f"[נכשל: {exc}]"
                print("נכשל")
        rows.append({"name": rf.name,
                     "duration": _fmt_duration(asr.duration_seconds(mp3)),
                     "audio": f"audio/{mp3.name}", **texts})

    loaded = asr.loaded_local_model_name()
    if loaded:
        print(f"\nהמודל המקומי שנטען בפועל: {loaded}")
        if loaded == "large-v3":
            print("זה וויספר הרגיל, לא מודל עברי — התמלול המקומי יהיה חלש יותר.")
    out = render_mod.write_compare(cfg.data_dir / "compare.html", rows)
    print(f"נוצר: {out}")
    print("תקשיבי להקלטה ותראי איזה טור קרוב יותר למה שנאמר, במיוחד בשמות.")
    if not args.no_open:
        webbrowser.open(out.resolve().as_uri())
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    cfg = load_config()
    state = State(cfg.data_dir / "state.json")
    return _build_page(cfg, state, open_browser=not args.no_open)


def _build_page(cfg, state: State, *, open_browser: bool) -> int:
    records = state.records()
    if not records:
        print("אין תמלולים שמורים. הריצי קודם: python run.py fetch")
        return 1

    transcripts = [{
        "index": i,
        "when": _short_when(r.get("when", "")),
        "caller": r.get("caller", ""),
        "text": r.get("transcript", ""),
    } for i, r in enumerate(records, 1)]

    print("מסכמת …", flush=True)
    digest, cost_line = summarize(transcripts)
    by_index = {m.index: m for m in digest.messages}

    messages = []
    for i, r in enumerate(records, 1):
        s = by_index.get(i)
        messages.append({
            "when": _short_when(r.get("when", "")),
            "caller": r.get("caller", ""),
            "duration": r.get("duration", ""),
            "speaker": s.speaker if s else "",
            "kind": s.kind if s else "אחר",
            "gist": s.gist if s else (r.get("transcript", "")[:90] or "—"),
            "detail": s.detail if s else "",
            "needs_reply": s.needs_reply if s else False,
            "transcript": r.get("transcript", ""),
            "audio": r.get("audio", ""),
        })

    out = render_mod.write(cfg.data_dir / "digest.html",
                           digest.headline, messages)
    print(f"\nהדף מוכן: {out}")
    if cost_line:
        print(f"עלות הסיכום: {cost_line}")
    for line in digest.headline:
        print(f"  • {line}")
    if open_browser:
        webbrowser.open(out.resolve().as_uri())
    return 0


def _short_when(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m %H:%M")
    except ValueError:
        return iso[:16]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("probe", help="הצגת תוכן השלוחה כפי שהקו מחזיר אותו")
    p.add_argument("--path", help="לדוגמה ivr2:/3")
    p.set_defaults(func=cmd_probe)

    p = sub.add_parser("fetch", help="הורדה, תמלול וסיכום של הודעות חדשות")
    p.add_argument("--path")
    p.add_argument("--limit", type=int, help="רק N ההודעות האחרונות")
    p.add_argument("--all", action="store_true", help="לתמלל גם מה שכבר תומלל")
    p.add_argument("--no-open", action="store_true", help="לא לפתוח דפדפן")
    p.set_defaults(func=cmd_fetch)

    p = sub.add_parser("compare", help="השוואת שני מנועי התמלול על אותן הודעות")
    p.add_argument("--path")
    p.add_argument("--limit", type=int, default=3)
    p.add_argument("--no-open", action="store_true")
    p.set_defaults(func=cmd_compare)

    p = sub.add_parser("render", help="ציור הדף מחדש מהתמלולים השמורים")
    p.add_argument("--no-open", action="store_true")
    p.set_defaults(func=cmd_render)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
