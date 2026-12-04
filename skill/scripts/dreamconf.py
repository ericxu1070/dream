"""Load .claude/dream.toml from the project root (the current directory). Every key is optional."""
import re
import tomllib
from pathlib import Path

ROOT = Path.cwd()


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
        "transcript_dirs": [pr / slug(ROOT) for pr in projects] + extra,
    }
