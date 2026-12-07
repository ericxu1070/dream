#!/usr/bin/env python3
"""Did dream's corrections stick? For each `Stale: "<phrase>"` line in a dream log entry, count the later
sessions whose replies still say the phrase. A hit means a session repeated the fact dream corrected."""
import argparse
import datetime
import re
import sys
import time
from pathlib import Path

import dreamconf
import transcript_digest as TD

ENTRY = re.compile(r"^## \[(\d{4}-\d{2}-\d{2})\] (\S+) \|")
STALE = re.compile(r'\bStale: "([^"]+)"')   # on its own line or closing a correction line


def stale_phrases(log_text, since):
    """[(entry_date, phrase)] from dream entries dated on or after `since`."""
    out, date = [], None
    for line in log_text.split("\n"):
        m = ENTRY.match(line)
        if m:
            date = datetime.date.fromisoformat(m.group(1)) if m.group(2) == "dream" else None
            continue
        if date and date >= since:
            out.extend((date, phrase) for phrase in STALE.findall(line))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--days", type=int, default=30, help="check corrections made in the last N days")
    ap.add_argument("--project-dir", type=Path, action="append")
    ap.add_argument("--log", type=Path)
    a = ap.parse_args()

    conf = dreamconf.load()
    today = datetime.date.today()
    phrases = stale_phrases((a.log or conf["log"]).read_text(encoding="utf-8"),
                            today - datetime.timedelta(days=a.days))
    if not phrases:
        print("no Stale: lines in dream entries of the last %d days" % a.days)
        return 0

    cutoff = time.time() - (a.days + 1) * 86400
    dirs = a.project_dir or conf["transcript_dirs"]
    sessions = []
    for p in (p for d in dirs if d.is_dir() for p in d.glob("*.jsonl") if p.stat().st_mtime >= cutoff):
        ts, entries = TD.parse_session(p)
        first = next((t for r, t in entries if r == "H"), None)
        if not ts or first is None or first.startswith(TD.HEADLESS):
            continue
        day = datetime.date.fromisoformat(ts[:10])
        sessions.append((day, p.stem, " ".join(t for r, t in entries if r == "A").lower()))

    recurred = 0
    for date, phrase in phrases:
        hits = [sid[:8] for day, sid, text in sessions if day > date and phrase.lower() in text]
        recurred += bool(hits)
        print(f"{'RECURRED' if hits else 'held':8} {date} \"{phrase}\"" + (f" in {', '.join(hits)}" if hits else ""))
    print(f"[{len(phrases)} corrections checked, {recurred} recurred]")
    if recurred:
        print("[a RECURRED fact still lives somewhere a session reads (a note, a skill, CLAUDE.md): "
              "fix it there if it is in dream's write scope, otherwise flag it]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
