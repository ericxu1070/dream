#!/usr/bin/env python3
"""Check a dream run's output against the rules a script can see. Prints one line per problem, each naming
its fix, and exits 1 if there is any. `--before` takes a copy of the memory file from before the run."""
import argparse
import datetime
import re
import sys
from pathlib import Path

import dreamconf

FLAG_CAP = 3
STALE_WORDS = (3, 8)
REVISIT = "## Things to revisit"
FLAG = re.compile(r"^- DREAM\b(?! \d{4}-\d{2}-\d{2}:)")   # a DREAM flag without its `DREAM YYYY-MM-DD:` prefix
OPEN_FLAG = re.compile(r"^- DREAM \d{4}-\d{2}-\d{2}:")
ENTRY = re.compile(r"^## \[(\d{4}-\d{2}-\d{2})\] (\S+) \|")
STALE = re.compile(r'^\s*(?:- )?Stale: "(.+)"\s*$')
TALLY = re.compile(r"^Tally: corrected \d+, demoted \d+, promoted \d+, reverted \d+, flagged \d+, backfilled \d+, "
                   r"recurred \d+ \(window \d+ days, \d+ sessions\)$")
TALLY_FORMAT = ("Tally: corrected N, demoted N, promoted N, reverted N, flagged N, backfilled N, recurred N "
                "(window N days, N sessions)")
DAYS = r"(?:mon|tues|wednes|thurs|fri|satur|sun)day"
RELATIVE = re.compile(
    r"\b(?:yesterday|tomorrow|tonight)\b"
    rf"|\b(?:next|last|this|coming) (?:week|weekend|month|quarter|semester|term|year|{DAYS})\b"
    r"|\bin (?:a|one|two|three|four|five|six|a few|a couple of|\d+) (?:days?|weeks?|months?)\b"
    r"|\b(?:\d+|a|one|two|three) (?:days?|weeks?|months?) (?:ago|from now)\b", re.I)


def memory_problems(text):
    out, section, n_open = [], None, 0
    for line in text.split("\n"):
        if line.startswith("## "):
            section = line.rstrip()
            continue
        if FLAG.match(line):
            out.append(f'flag without a date: "{line[:80]}". Fix: write it as `- DREAM YYYY-MM-DD: <question>`.')
        if section == REVISIT and OPEN_FLAG.match(line):
            n_open += 1
        m = RELATIVE.search(line)
        if m and not line.startswith(("- [RESOLVED", "- [DONE")):
            out.append(f'relative date "{m.group(0)}" in memory: "{line[:80]}". Fix: rewrite it as an absolute date '
                       "counted from the session or log entry that wrote it, or flag it when that date is unknown.")
    if n_open > FLAG_CAP:
        out.append(f"{n_open} open DREAM flags, cap {FLAG_CAP}. Fix: move the newest extra ones to the log entry "
                   "under `Flags held`.")
    return out


def log_problems(text, date):
    """Problems with the `dream` entry dated `date` (the newest one if several)."""
    lines, start = text.split("\n"), None
    for i, line in enumerate(lines):
        m = ENTRY.match(line)
        if m and m.group(1) == date and m.group(2) == "dream":
            start = i
            break
    if start is None:
        return [f"no `## [{date}] dream | memory consolidation` entry in the log. Fix: write it (it also sets the "
                "next run's window)."]
    body = []
    for line in lines[start + 1:]:
        if ENTRY.match(line):
            break
        body.append(line)
    out = []
    talls = [l for l in body if l.startswith("Tally:")]
    if len(talls) != 1 or not TALLY.match(talls[0].strip()):
        out.append(f"the dream entry needs exactly one tally line in the form `{TALLY_FORMAT}`.")
    lo, hi = STALE_WORDS
    for line in body:
        s = STALE.match(line)
        if s and not lo <= len(s.group(1).split()) <= hi:
            out.append(f'Stale: "{s.group(1)}" has {len(s.group(1).split())} words. Fix: use a distinctive phrase '
                       f"of {lo} to {hi} words from the old line.")
    return out


def lost_lines(before, after, log_text):
    """Lines of `before` that are gone from `after` and do not appear in the log: deleted, not moved."""
    kept = set(after.split("\n"))
    return [l for l in before.split("\n") if l.strip() and not l.startswith("#") and l not in kept
            and l.strip().removeprefix("- ") not in log_text]


def main():
    conf = dreamconf.load()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--memory", type=Path, default=conf["memory"])
    ap.add_argument("--log", type=Path, default=conf["log"])
    ap.add_argument("--before", type=Path, help="the memory file as it was before the run (default: the copy "
                                                 "prune_memory.py took at the start of this run, if any)")
    ap.add_argument("--date", default=datetime.date.today().isoformat(), help="the run's date (default today)")
    a = ap.parse_args()

    a.before = a.before or dreamconf.snapshot(a.memory)
    mem, log = a.memory.read_text(encoding="utf-8"), a.log.read_text(encoding="utf-8")
    problems = memory_problems(mem) + log_problems(log, a.date)
    if a.before:
        problems += [f'line removed from memory but not in the log: "{l[:80]}". Fix: add it verbatim to the dream '
                     "entry (move, never delete)." for l in lost_lines(a.before.read_text(encoding="utf-8"), mem, log)]
    for p in problems:
        print("check_run:", p)
    print(f"[{len(problems)} problems]")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
