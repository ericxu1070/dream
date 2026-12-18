#!/usr/bin/env python3
"""Print a compact digest of recent Claude Code and Codex sessions: human messages, each turn's final reply, and the
files each session wrote. `--gate` prints only whether a dream run has anything to read (exit 0) or not (exit 3)."""
import argparse
import json
import re
import sys
import time
from pathlib import Path

import dreamconf

HUMAN_MAX = 600
FILES_MAX = 8
WRITE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
REPLY_MAX = 400
HEADLESS = ("/daily-brief", "/dream")
NOT_HUMAN_PREFIXES = (
    "<local-command-", "<task-notification", "<bash-", "<system-reminder",
    "Another Claude session sent a message", "[Request interrupted",
)
REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
COMMAND = re.compile(r"<command-name>(/[^<]+)</command-name>(?:.*?<command-args>(.*?)</command-args>)?", re.S)


def clip(s, n):
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 3] + "..."


def human_text(content):
    """Return what the human typed in a user record, or None if it is not a human message."""
    if isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return None
        content = "\n".join(
            b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"
        )
    if not isinstance(content, str):
        return None
    content = REMINDER.sub("", content).strip()
    m = COMMAND.search(content)
    if m:
        return (m.group(1) + " " + (m.group(2) or "")).strip()
    if not content or content.startswith(NOT_HUMAN_PREFIXES):
        return None
    return content


def assistant_text(content):
    if not isinstance(content, list):
        return ""
    parts = [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
    return REMINDER.sub("", "\n".join(parts)).strip()


# Shell writes are only guessed: the target of a `>`/`>>` redirect or of `tee`. Scripts that open files
# themselves are invisible here, so the command text is also kept for name matching (see `mentions`).
REDIRECT = re.compile(r"""(?:(?<![-=<>\d])>>?|\btee(?:\s+-a)?)\s*(?:"([^"]+)"|'([^']+)'|([^\s"'|;&<>()]+))""")
HEREDOC = re.compile(r"""<<-?\s*['"]?(\w+)['"]?[^\n]*\n.*?^\s*\1\s*$""", re.S | re.M)
PATHLIKE = re.compile(r"^[\w.~/-][\w .~/+-]*(?:/[\w .+-]+|\.\w{1,6})$")
WRITE_WORDS = ("write", "sed -i", "open(", "cp ", "mv ")   # with the file name in the command: a likely write


def redirect_targets(command):
    """Guess the files a shell command writes: `>`/`>>`/`tee` targets outside heredoc bodies that look like paths."""
    shell = HEREDOC.sub("", command)
    out = []
    for m in REDIRECT.finditer(shell):
        t = next(g for g in m.groups() if g)
        if not t.startswith(("/dev/", "&", "-")) and "$" not in t and PATHLIKE.match(t):
            out.append(t)
    return out


def written_paths(content, commands=None):
    """file_path of every Write/Edit tool call in an assistant message, plus shell redirect targets.

    If `commands` is a list, each Bash command string is appended to it."""
    if not isinstance(content, list):
        return []
    out = []
    for b in content:
        if not (isinstance(b, dict) and b.get("type") == "tool_use" and isinstance(b.get("input"), dict)):
            continue
        inp = b["input"]
        if b.get("name") in WRITE_TOOLS and (inp.get("file_path") or inp.get("notebook_path")):
            out.append(inp.get("file_path") or inp.get("notebook_path"))
        elif b.get("name") == "Bash" and isinstance(inp.get("command"), str):
            if commands is not None:
                commands.append(inp["command"])
            out.extend(redirect_targets(inp["command"]))
    return out


def recent_files(conf, override, cutoff):
    files = {p.resolve() for d in override or conf["transcript_dirs"]
             for p in d.glob("*.jsonl") if p.stat().st_mtime >= cutoff}
    for root in [] if override else conf["codex_sessions"]:
        for p in root.glob("*/*/*/rollout-*.jsonl"):
            if p.stat().st_mtime < cutoff:
                continue
            try:
                with p.open(encoding="utf-8") as f:
                    meta = json.loads(f.readline())
                cwd = Path(meta["payload"]["cwd"])
                if meta["type"] == "session_meta" and (cwd == dreamconf.ROOT or any(
                        cwd.match(str(w)) for w in conf["worktrees"])):
                    files.add(p.resolve())
            except (ValueError, KeyError, TypeError, OSError):
                continue
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


def parse_session(path, writes=None, commands=None):
    """Return (first_timestamp, [(role, text)]) streaming the file; role is 'H' or 'A'.

    If `writes` is a list, the paths the session's Write/Edit calls touched are appended to it, in order."""
    first_ts = None
    entries = []
    pending = None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if not isinstance(r, dict) or r.get("isSidechain") or r.get("isMeta"):
                continue
            kind = r.get("type")
            if kind == "event_msg" and writes is not None:
                event = r.get("payload") or {}
                item = event.get("item") or {}
                cmd = item.get("command")
                if (event.get("type") == "item_completed" and item.get("type") == "CommandExecution"
                        and item.get("exit_code") == 0 and isinstance(cmd, list) and len(cmd) >= 3
                        and cmd[1] in ("-lc", "-c") and isinstance(cmd[2], str)):
                    if commands is not None:
                        commands.append(cmd[2])
                    for target in redirect_targets(cmd[2]):
                        dest = str(Path(item.get("cwd") or dreamconf.ROOT) / Path(target).expanduser())
                        if dest not in writes:
                            writes.append(dest)
                continue
            if kind == "response_item":
                item = r.get("payload") or {}
                if item.get("type") != "message":
                    continue
                kind = item.get("role")
                body = "\n".join(c.get("text", "") for c in item.get("content", [])
                                 if c.get("type") in ("input_text", "output_text"))
                if body.lstrip().startswith(("# AGENTS.md instructions", "<environment_context>", "<turn_aborted>")):
                    continue
                r["message"] = {"content": [{"type": "text", "text": body}]}
            if kind not in ("user", "assistant"):
                continue
            msg = r.get("message")
            if not isinstance(msg, dict):
                continue
            if first_ts is None:
                first_ts = r.get("timestamp")
            if kind == "user":
                text = human_text(msg.get("content"))
                if text is None:
                    continue
                if pending:
                    entries.append(("A", pending))
                    pending = None
                entries.append(("H", text))
            else:
                if writes is not None:
                    writes.extend(p for p in written_paths(msg.get("content"), commands) if p not in writes)
                text = assistant_text(msg.get("content"))
                if text:
                    pending = text
    if pending:
        entries.append(("A", pending))
    return first_ts, entries


def short(path, root):
    p = Path(path)
    try:
        return str(p.relative_to(root))
    except ValueError:
        return str(p).replace(str(Path.home()), "~", 1)


def render(sid, ts, entries, budget, files=(), root=None):
    """Render one session within budget chars; return (text, truncated)."""
    head = f"## session {sid} {ts or '?'}"
    if files:
        names = [short(f, root or Path.cwd()) for f in files[:FILES_MAX]]
        more = f" (+{len(files) - FILES_MAX})" if len(files) > FILES_MAX else ""
        head += "\nwrote: " + ", ".join(names) + more
    lines = [("H: " + clip(t, HUMAN_MAX)) if r == "H" else ("A: " + clip(t, REPLY_MAX))
             for r, t in entries]
    room = budget - len(head) - 1
    if sum(len(l) + 1 for l in lines) <= room:
        return "\n".join([head, *lines]), False
    # Decisions land at the end of a session, so the tail gets two thirds of the budget.
    room -= 40
    first, used = [], 0
    for l in lines:
        if used + len(l) + 1 > room // 3:
            break
        first.append(l)
        used += len(l) + 1
    last, used = [], 0
    for l in reversed(lines[len(first):]):
        if used + len(l) + 1 > room - room // 3:
            break
        last.append(l)
        used += len(l) + 1
    omitted = len(lines) - len(first) - len(last)
    return "\n".join([head, *first, f"[{omitted} messages omitted]", *reversed(last)]), True


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--days", type=float, help="default: days since the last dream log entry plus 1, or 8")
    ap.add_argument("--gate", action="store_true",
                    help="print a one-line verdict; exit 3 when no session in the window wrote a file other than "
                         "the session log and no auto-memory file changed unexplained")
    ap.add_argument("--project-dir", type=Path, action="append",
                    help="repeatable; default: this project's transcript dir in every profile in .claude/dream.toml")
    ap.add_argument("--max-chars", type=int, default=150000)
    a = ap.parse_args()

    conf = dreamconf.load()
    if a.days is None:
        log = conf["log"]
        a.days = dreamconf.window_days(log.read_text(encoding="utf-8")) if log.exists() else 8
    cutoff = time.time() - a.days * 86400
    files = recent_files(conf, a.project_dir, cutoff)

    sessions, all_writes, all_commands, last_dream = [], set(), [], 0.0
    for p in files:
        writes = []
        ts, entries = parse_session(p, writes, all_commands)
        all_writes.update(str(Path(w).expanduser().resolve()) for w in writes)
        first = next((t for r, t in entries if r == "H"), None)
        if first is not None and first.startswith("/dream"):
            last_dream = max(last_dream, p.stat().st_mtime)
        if first is None or first.startswith(HEADLESS):
            continue
        sessions.append((p.stem, ts, entries, writes, p.stat().st_mtime))

    # Auto-memory files changed in the window that no session (headless dream runs included) wrote:
    # another writer, such as Claude Code's built-in auto-dream, is editing the same folder.
    unexplained = sorted({str(m.resolve()): short(m.resolve(), Path.cwd())
                          for d in ([] if a.project_dir else conf["memory_dirs"])
                         if d.is_dir() for m in d.glob("*.md")
                         if m.stat().st_mtime >= cutoff and str(m.resolve()) not in all_writes
                         and not any(m.name in c and any(w in c for w in WRITE_WORDS)
                                     for c in all_commands)}.values())
    # The gate counts sessions active since the last /dream run that wrote inside the project (the session
    # log alone excepted: routine refreshes) or the auto-memory folder. Other repos and ~/Documents do not count.
    root, log_path = Path.cwd().resolve(), conf["log"].resolve()
    mem_dirs = [d.resolve() for d in conf["memory_dirs"] if d.exists()]

    def counts(w):
        p = Path(w).expanduser()
        p = (p if p.is_absolute() else root / p).resolve()
        return p != log_path and (p.is_relative_to(root) or any(p.is_relative_to(d) for d in mem_dirs))
    n_writing = sum(s[4] > last_dream and any(counts(w) for w in s[3]) for s in sessions)

    # Codex shell edits have no reliable file list. Include read-only decisions too.
    n_codex = sum(s[0].startswith("rollout-") and s[4] > last_dream for s in sessions)
    if a.gate:
        print(f"window {a.days:g} days: {len(sessions)} sessions, {n_codex} new Codex, {n_writing} wrote project files since the last run, "
              f"{len(unexplained)} unexplained auto-memory changes")
        return 0 if n_writing or n_codex or unexplained else 3

    footer_room = 120
    remaining = a.max_chars - footer_room
    blocks, truncated = [], 0
    for i, (sid, ts, entries, writes, _) in enumerate(sessions):
        budget = remaining // (len(sessions) - i)
        text, cut = render(sid, ts, entries, budget, writes)
        blocks.append(text)
        remaining -= len(text) + 2
        truncated += cut
    print("\n\n".join(blocks))
    print(f"\n[{len(sessions)} sessions included, {truncated} truncated, window {a.days:g} days; "
          "wrote: lists Write/Edit targets and shell redirects only, not files a script wrote itself]")
    if unexplained:
        print("[auto-memory changed with no session writing it: " + ", ".join(unexplained)
              + " (another writer, such as Claude Code's auto-dream, edits this folder: read these as notes and "
                "flag the overlap)]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
