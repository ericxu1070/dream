#!/usr/bin/env python3
"""Check a dream run's output against the rules a script can see. Prints one line per problem, each naming
its fix, and exits 1 if there is any. `--before` takes a copy of the memory file from before the run."""
import argparse
import datetime
import re
import sys
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

import dreamconf
from stick_check import STALE

FLAG_CAP = 3
STALE_WORDS = (3, 8)
REVISIT = "## Things to revisit"
FLAG = re.compile(r"^- DREAM\b(?! \d{4}-\d{2}-\d{2}:)")   # a DREAM flag without its `DREAM YYYY-MM-DD:` prefix
OPEN_FLAG = re.compile(r"^- DREAM \d{4}-\d{2}-\d{2}:")
FLAG_PARTS = ("Proposed:", "Evidence:", "Default:")   # what makes a flag answerable with `y` or `n`
ENTRY = re.compile(r"^## \[(\d{4}-\d{2}-\d{2})\] (\S+) \|")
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


def memory_problems(text, user="user"):
    out, section, n_open = [], None, 0
    for line in text.split("\n"):
        if line.startswith("## "):
            section = line.rstrip()
            continue
        if FLAG.match(line):
            out.append(f'flag without a date: "{line[:80]}". Fix: write it as `- DREAM YYYY-MM-DD: <question>`.')
        if section == REVISIT and OPEN_FLAG.match(line):
            n_open += 1
            missing = ", ".join(p.rstrip(":") for p in FLAG_PARTS if p not in line)
            if missing and not dreamconf.answered_inline(line, user):   # an inline answer is applied, not rewritten
                out.append(f'flag missing {missing}: "{line[:80]}". Fix: rewrite it in place (date it today, keep '
                           "the old date as `(held since ...)`, put the old line in the log entry) as `- DREAM "
                           "YYYY-MM-DD: <question>? Proposed: <action>. Evidence: <file>. Default: <action or no "
                           "default>.`")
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
    for phrase in STALE.findall("\n".join(body)):
        if not lo <= len(phrase.split()) <= hi:
            out.append(f'Stale: "{phrase}" has {len(phrase.split())} words. Fix: use a distinctive phrase '
                       f"of {lo} to {hi} words from the old line.")
    return out


def lost_lines(before, after, log_text):
    """Lines of `before` that are gone from `after` and do not appear in the log: deleted, not moved."""
    kept = set(after.split("\n"))
    return [l for l in before.split("\n") if l.strip() and not l.startswith("#") and l not in kept
            and l.strip().removeprefix("- ") not in log_text]


CLOSED = ("- [RESOLVED", "- [DONE")
SESSIONS = "## Recent sessions"
POINTER = re.compile(r"(?:(?:full|old) line|history|detail in)?:?\s*\blog \d{4}-\d{2}-\d{2}\b.*", re.I)  # a stub's log pointer
EDIT_SHARE = 0.5   # a new line sharing this share of the shorter one's words with a removed line is an edit of it


def fact_lines(text):
    """The open fact lines of a memory file: bullets outside `## Recent sessions`, not yet resolved."""
    section, out = None, []
    for line in text.split("\n"):
        if line.startswith("## "):
            section = line.rstrip()
        elif section != SESSIONS and line.startswith("- ") and not line.startswith(CLOSED):
            out.append(line)
    return out


def edited(a, b):
    """Whether `a` and `b` are versions of one line: they share, in order, at least EDIT_SHARE of the shorter one's
    words and at least 3 words, so a short stub left by a demotion still counts as an edit."""
    words = lambda s: re.findall(r"\w+", POINTER.sub("", s).lower())
    a, b = words(a), words(b)
    n = sum(x.size for x in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    return n >= max(3, EDIT_SHARE * min(len(a), len(b)))


def same_line(a, b):
    """`edited()` for user-tagged lines, with their tags already removed. Dates (`YYYY-MM-DD`) and relative dates
    (`RELATIVE`) are left out first, so making a date absolute is no change and a shared date never makes two lines
    one. A short pair (the shorter under 5 words) is an edit when the first word matches and they share 2 words, or
    all of the shorter; a longer pair uses `edited()`'s rule."""
    undated = lambda s: RELATIVE.sub(" ", re.sub(r"\d{4}-\d{2}-\d{2}", " ", POINTER.sub("", s)))
    words = lambda s: re.findall(r"\w+", undated(s).lower())
    a, b = words(a), words(b)
    if not a or not b:
        return False
    n = sum(m.size for m in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    short = min(len(a), len(b))
    if short < 5:
        return a[0] == b[0] and n >= min(2, short)
    return n >= max(3, EDIT_SHARE * short)


def closes(closed, line, tag, ed):
    """Whether the `[RESOLVED`/`[DONE` line `closed` closes `line`: its text between the bracket and the last ` -> `
    keeps `line`'s tag and holds `line`'s text (case and spacing ignored) or an edit of it by `ed`. A shared tag alone
    does not count, nor does a closed `DREAM` flag that quotes the line."""
    norm = lambda s: " ".join(s.split()).lower()
    m = re.search(r"\[(?:RESOLVED|DONE)[^\]]*\]\s*", closed)
    head = closed[m.end():].rsplit(" -> ", 1)[0] if m else ""
    if tag not in head or re.match(r"\s*DREAM \d{4}-\d{2}-\d{2}:", head):
        return False
    return norm(line.removeprefix("- ")) in norm(head) or ed(line, head)


def provenance_problems(before, after, log_text, user="user", inferred="inferred"):
    """A user-stated line (one with a `(<user> YYYY-MM-DD)` tag) must stay open in memory, keeping its tag, unless
    the user's own words changed it: an edited line with a newer user tag, or a `[RESOLVED`/`[DONE` copy of that
    line (see `closes`) in memory or the log with a user tag after its ` -> `. Lines match by text, never by a shared
    tag: tags are left out when judging an edit. A line the run added, rather than edited, must carry a user or
    inferred tag. `DREAM` flags are exempt: a tag quoted in one neither protects nor needs protecting."""
    u, inf = dreamconf.user_tag_re(user), dreamconf.inferred_tag_re(inferred)
    date = lambda tag: tag[-11:-1]
    old, new = fact_lines(before), [l for l in fact_lines(after) if not l.startswith("- DREAM ")]
    added = [l for l in new if l not in old]
    closed = [l for l in after.split("\n") + log_text.split("\n")
              if ("[RESOLVED" in l or "[DONE" in l) and " -> " in l and u.search(l.rsplit(" -> ", 1)[1])]
    ed = lambda a, b: same_line(u.sub("", a), u.sub("", b))
    out, kept = [], Counter(new)
    for line in old:
        if kept[line] > 0:                                   # still there, word for word
            kept[line] -= 1
            continue
        for tag in ([] if line.startswith("- DREAM ") else u.findall(line)):
            if not (any(tag in l and ed(line, l) for l in added)                    # edited, tag kept
                    or any(closes(c, line, tag, ed) for c in closed)
                    or any(ed(line, l) and any(date(t) > date(tag) for t in u.findall(l)) for l in added)):
                out.append(f'user-stated line dropped or changed without the user\'s words: "{line[:80]}". Fix: put '
                           f"it back with its tag {tag}; if you think it is done or wrong, ask with a DREAM flag.")
    gone = [l for l in old if l not in new]
    for line in added:
        if not (u.search(line) or inf.search(line) or any(ed(line, g) for g in gone)):
            out.append(f'added line has no provenance tag: "{line[:80]}". Fix: end it with ({user} YYYY-MM-DD) if '
                       f"the user said it, else ({inferred}: <source>).")
    return out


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
    problems = memory_problems(mem, conf["user_tag"]) + log_problems(log, a.date)
    if a.before:
        before = a.before.read_text(encoding="utf-8")
        problems += [f'line removed from memory but not in the log: "{l[:80]}". Fix: add it verbatim to the dream '
                     "entry (move, never delete)." for l in lost_lines(before, mem, log)]
        problems += provenance_problems(before, mem, log, conf["user_tag"], conf["inferred_tag"])
    for p in problems:
        print("check_run:", p)
    print(f"[{len(problems)} problems]")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
