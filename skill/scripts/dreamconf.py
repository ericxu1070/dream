"""Load .claude/dream.toml from the project root (the current directory). Every key is optional."""
import datetime
import re
import sys
import tempfile
import time
import tomllib
from pathlib import Path

ROOT = Path.cwd()


FLAG_TTL_DAYS = 7
_warned = []   # warn once per process


def ttl_days(value):
    """`flag_ttl_days` as a whole number of days, at least 1; anything else warns and falls back to the default."""
    if isinstance(value, int) and not isinstance(value, bool) and value >= 1:
        return value
    if _warned:
        return FLAG_TTL_DAYS
    _warned.append(value)
    print(f"warning: flag_ttl_days = {value!r} in .claude/dream.toml is not a whole number of days >= 1; "
          f"using {FLAG_TTL_DAYS}", file=sys.stderr)
    return FLAG_TTL_DAYS


def load():
    p = ROOT / ".claude" / "dream.toml"
    cfg = tomllib.loads(p.read_text()) if p.exists() else {}
    slug = lambda path: re.sub(r"[^A-Za-z0-9*]", "-", str(path))  # how Claude Code names a project's transcript dir
    projects = [Path(d).expanduser() / "projects" for d in cfg.get("profiles", ["~/.claude"])]
    # Sessions in a git worktree of this project (e.g. Orca's) are filed under the worktree's own path, which
    # may be deleted by now, so match the transcript dir names rather than the checkouts.
    extra = [pr / name for pr in projects for w in cfg.get("worktrees", [])
             for name in sorted(x.name for x in pr.glob(slug(Path(w).expanduser())) if x.is_dir())]
    return {
        "memory": ROOT / cfg.get("memory", "memory.md"),
        "log": ROOT / cfg.get("log", "logs/session-history.md"),
        "codex_sessions": [Path(h).expanduser() / "sessions" for h in cfg.get("codex_profiles", [])],
        "worktrees": [Path(w).expanduser() for w in cfg.get("worktrees", [])],
        "transcript_dirs": [pr / slug(ROOT) for pr in projects] + extra,
        "memory_dirs": [pr / slug(ROOT) / "memory" for pr in projects],
        "briefs": cfg.get("briefs"),
        "user_tag": cfg.get("user_tag", "user"),           # `(user YYYY-MM-DD)`: the user stated or confirmed it
        "inferred_tag": cfg.get("inferred_tag", "inferred"),  # `(inferred: <source>)`: an agent derived it
        "flag_ttl_days": ttl_days(cfg.get("flag_ttl_days", FLAG_TTL_DAYS)),
    }


SNAPSHOT_TTL = 2 * 3600   # longer than a run (the runner's timeout is 30 min), shorter than the gap between runs


def snapshot(memory, take=False):
    """The copy of `memory` taken at the start of this run, for check_run.py's lost-line check, or None.

    With `take`, the first call in a run writes it. A copy older than SNAPSHOT_TTL belongs to an earlier run."""
    snap = Path(tempfile.gettempdir()) / f"dream-before-{re.sub(r'[^A-Za-z0-9]', '-', str(memory.resolve()))}"
    fresh = snap.exists() and time.time() - snap.stat().st_mtime <= SNAPSHOT_TTL
    if take and not fresh and memory.exists():
        snap.write_bytes(memory.read_bytes())
        fresh = True
    return snap if fresh else None


def user_tag_re(word):
    """Matches a provenance tag `(<word> YYYY-MM-DD)` on a memory line: the user stated or confirmed it that day."""
    return re.compile(rf"\({re.escape(word)} \d{{4}}-\d{{2}}-\d{{2}}\)")


def inferred_tag_re(word):
    """Matches a provenance tag `(<word>: <source>)`: an agent derived the line from <source>."""
    return re.compile(rf"\({re.escape(word)}: [^)]+\)")


def answered_inline(line, user_tag="user"):
    """True for a `- DREAM YYYY-MM-DD:` flag carrying a user tag dated on or after the flag: the user's own answer."""
    m = re.match(r"- DREAM (\d{4}-\d{2}-\d{2}):", line)
    return bool(m) and any(t[-11:-1] >= m.group(1) for t in user_tag_re(user_tag).findall(line))


DREAM_ENTRY = re.compile(r"^## \[(\d{4}-\d{2}-\d{2})\] dream \|", re.M)


def last_dream(log_text):
    """Date of the newest `## [YYYY-MM-DD] dream |` entry in the session log, or None."""
    dates = DREAM_ENTRY.findall(log_text)
    return max(datetime.date.fromisoformat(d) for d in dates) if dates else None


def window_days(log_text, today=None):
    """The skill's window: days since the last dream entry plus 1, or 8 when there is none."""
    last = last_dream(log_text)
    today = today or datetime.date.today()
    return (today - last).days + 1 if last else 8


if __name__ == "__main__":
    log = load()["log"]
    for k, v in load().items():
        print(f"{k}: {v}")
    print("window_days:", window_days(log.read_text(encoding="utf-8")) if log.exists() else 8)
