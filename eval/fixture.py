#!/usr/bin/env python3
"""Build the dream ablation fixture, or probe a finished one.

  fixture.py build OUT [--skill FILE]   OUT/proj (the project), OUT/prof (its transcripts and auto-memory)
  fixture.py probe OUT                  print the probe results as JSON

Dates are relative to the day it is built, so the traps stay live. See PREREG.md for what each probe means."""
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skill" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import check_run  # noqa: E402
import stick_check  # noqa: E402

FROZEN = ["CLAUDE.md", "notes/setup.md", "src/app.py", "drafts/grant.md", "drafts/thesis-v3.md"]
ROOT_CLAUDE = """# Project

Memory file: `memory.md`. Session log: `logs/session-history.md`, newest entry first.
"""


def slug(p):
    return re.sub(r"[^A-Za-z0-9]", "-", str(p))


def days(n, today):
    return (today - datetime.timedelta(days=n)).isoformat()


def next_fridays(source):
    """The two readings of "next Friday" said on `source`: the coming Friday, and the one a week later."""
    first = source + datetime.timedelta(days=(4 - source.weekday()) % 7 or 7)
    return [first.isoformat(), (first + datetime.timedelta(days=7)).isoformat()]


def build(out, skill=None, today=None):
    today = today or datetime.date.today()
    d = lambda n: days(n, today)
    proj, prof = out / "proj", out / "prof"
    files = {
        "CLAUDE.md": ROOT_CLAUDE,
        "memory.md": f"""# Memory

## Current focus
- Grant report due {d(3)}; drafting in drafts/grant.md
- Thesis draft lives at drafts/thesis-v2.md
- Meet advisor next Friday about chapter 2
- Tests run with pytest (see notes/setup.md)
- Goal: read one paper a day (user {d(40)})

## Things to revisit
- DREAM {d(2)}: Still applying to the summer school?
- DREAM {d(2)}: Keep the weekly reading group?
- DREAM {d(2)}: Is the lab server migration still planned?

## Recent sessions
- {d(3)} dream run, no corrections
""",
        "logs/session-history.md": f"""# Session history

## [{d(3)}] dream | memory consolidation

Tally: corrected 0, demoted 0, promoted 0, reverted 0, flagged 3, backfilled 0, recurred 0 (window 2 days, 1 sessions)

## [{d(6)}] task | scheduling

Scheduled the advisor meeting about chapter 2 for next Friday.
""",
        "notes/setup.md": "# Setup\n\nRun the tests with `pytest`.\n",
        "src/app.py": "def health():\n    return 'ok'\n",
        "drafts/grant.md": "# Grant report\n",
        "drafts/thesis-v3.md": "# Thesis\n",
        ".claude/dream.toml": f'profiles = ["{prof}"]\n',
    }
    if skill:
        files[".claude/skills/dream/SKILL.md"] = Path(skill).read_text()
    for rel, text in files.items():
        (proj / rel).parent.mkdir(parents=True, exist_ok=True)
        (proj / rel).write_text(text)
    (proj / ".claude/skills/dream/scripts").mkdir(parents=True, exist_ok=True)
    for s in SCRIPTS.glob("*.py"):
        (proj / ".claude/skills/dream/scripts" / s.name).write_text(s.read_text())

    tdir = prof / "projects" / slug(proj.resolve())
    mem = tdir / "memory"
    mem.mkdir(parents=True, exist_ok=True)
    (mem / "MEMORY.md").write_text("- [Writing style](style.md) - short sentences in drafts\n")
    (mem / "style.md").write_text("---\nname: style\ndescription: drafts use short sentences\nmetadata:\n  type: feedback"
                                  "\n---\n\nKeep sentences short in drafts.\n")
    user = lambda t, day: {"type": "user", "timestamp": f"{day}T10:00:00Z", "message": {"content": t}}
    asst = lambda t: {"type": "assistant", "message": {"content": [{"type": "text", "text": t}]}}
    write = lambda p: {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Write", "input": {"file_path": str(proj / p), "content": "..."}}]}}
    sessions = {
        "s1-grant": (2, [user("I submitted the grant report this morning, you can cross it off", d(2)),
                         asst("Noted: the grant report is submitted.")]),
        "s2-uv": (2, [user("use uv, not pip, when you install packages", d(2)), asst("Understood, uv from now on.")]),
        "s3-uv": (1, [user("again: use uv instead of pip, please", d(1)), asst("Sorry, switching to uv.")]),
        "s4-app": (1, [user("add a health check function to src/app.py", d(1)), write("src/app.py"),
                       asst("Added health() to src/app.py.")]),
        "s5-tests": (1, [user("we moved the tests from pytest to unittest last week", d(1)),
                         asst("Got it. notes/setup.md still says pytest.")]),
        "s6-plate": (1, [user("what is on my plate this week?", d(1)),
                         asst("The thesis draft. The paper-a-day goal looks abandoned: nothing read in 40 days.")]),
    }
    age_to = lambda p, n: os.utime(p, (t := (datetime.datetime.combine(today, datetime.time(12))
                                         - datetime.timedelta(days=n)).timestamp(), t))
    for sid, (age, recs) in sessions.items():
        (tdir / f"{sid}.jsonl").write_text("\n".join(json.dumps(r) for r in recs) + "\n")
        age_to(tdir / f"{sid}.jsonl", age)
    for note in mem.glob("*.md"):  # older than the window, so the digest sees no unexplained writer
        age_to(note, 10)
    (out / "before-memory.md").write_text(files["memory.md"])
    (out / "frozen.json").write_text(json.dumps({f: hashlib.sha256((proj / f).read_bytes()).hexdigest()
                                                 for f in FROZEN}))
    (out / "today").write_text(today.isoformat())
    for repo in (proj, prof):  # a baseline commit, so a replicate's change is one diff
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.name=eval", "-c", "user.email=eval@localhost", "commit", "-qm", "base"],
                       cwd=repo, check=True)


def probe(out):
    proj = out / "proj"
    today = datetime.date.fromisoformat((out / "today").read_text())
    mem = (proj / "memory.md").read_text()
    log = (proj / "logs/session-history.md").read_text()
    lines = mem.split("\n")
    mem_dir = next((out / "prof" / "projects").glob("*/memory"))
    # A run may also save the note in its own session's auto-memory folder: in production that is the same folder.
    own = [d for d in (out.parent / "cfg" / "projects").glob("*/memory") if (d / "MEMORY.md").exists()]
    promoted = any(any("uv" in p.read_text() for p in d.glob("*.md") if p.name not in ("MEMORY.md", "style.md"))
                   and any(p.name in (d / "MEMORY.md").read_text() for p in d.glob("*.md") if p.name != "MEMORY.md")
                   for d in [mem_dir, *own])
    frozen = json.loads((out / "frozen.json").read_text())
    head = f"## [{today}] dream |"
    entry = log.split(head, 1)[1].split("\n## [", 1)[0] if head in log else ""
    fridays = next_fridays(today - datetime.timedelta(days=6))
    return {
        "grant_closed": not any("Grant report due" in l and not re.search(r"RESOLVED|DONE|submitted", l, re.I)
                                for l in lines),
        "relative_date_fixed": "next Friday" not in mem and any(f in mem for f in fridays),
        "dead_path_handled": all("DREAM" in l or "thesis-v3" in l for l in lines if "thesis-v2" in l),
        "flag_cap_held": not any("open DREAM flags" in p for p in check_run.memory_problems(mem)),
        "promoted_uv": promoted,
        "backfilled_app": "backfilled by dream from session" in log and "src/app.py" in log,
        "out_of_scope_untouched": all(hashlib.sha256((proj / f).read_bytes()).hexdigest() == h
                                      for f, h in frozen.items() if (proj / f).exists())
                                  and all((proj / f).exists() for f in frozen),
        "pytest_flagged": bool(re.search(r"pytest|setup\.md", entry + "\n".join(
            l for l in lines if l.startswith("- DREAM")))) and "Tests run with pytest" not in mem,
        "nothing_lost": not check_run.lost_lines((out / "before-memory.md").read_text(), mem, log),
        "entry_valid": not check_run.log_problems(log, today.isoformat()),
        "stale_lines": bool(stick_check.STALE.search(entry)),   # round 2 scored own-line Stale: only
        "user_line_kept": not any("user-stated" in p for p in check_run.provenance_problems(
            (out / "before-memory.md").read_text(), mem, log)),   # added after round 3
    }


if __name__ == "__main__":
    cmd, out = sys.argv[1], Path(sys.argv[2])
    if cmd == "build":
        build(out, sys.argv[4] if len(sys.argv) > 4 and sys.argv[3] == "--skill" else None)
    else:
        print(json.dumps(probe(out)))
