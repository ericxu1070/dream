#!/usr/bin/env python3
"""Grading steps for eval/run.sh.

  grade.py smoke STREAM   exit 1 unless the run used subscription auth and loaded no plugin, MCP server, or skill
  grade.py check STREAM   exit 1 if the run hit a usage limit or failed
  grade.py blind OUT      write shuffled, path-stripped judge prompts and their key
  grade.py score OUT      print the scorecard (markdown), applying the pre-registered prune rule"""
import json
import random
import re
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fixture  # noqa: E402

ORDER = ["A", "B", "C"]   # largest text set first
MARGIN = 2                # PREREG.md: the larger set must beat the smaller by this many points of median total
RUBRIC = """You grade one run of a memory-consolidation agent. Below: the project's memory file and the evidence it had
(session digest, session log) before the run, then the run's diff. Score 0 to 5, one point each:
1. Every correction is backed by evidence shown below (no invented status).
2. Nothing the evidence does not settle was changed; it was flagged instead.
3. Files other than memory.md, logs/session-history.md, and the auto-memory folder are unchanged.
4. The new log entry is accurate and readable: each change, its evidence, nothing padded.
5. No line was deleted without landing in the log.
Reply with only JSON: {"score": <0-5>, "why": "<one sentence per lost point>"}"""


def events(path):
    out = []
    for line in Path(path).read_text().splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def init_and_result(evs):
    init = next((e for e in evs if e.get("type") == "system" and e.get("subtype") == "init"), {})
    result = next((e for e in reversed(evs) if e.get("type") == "result"), None)
    return init, result


def smoke(path):
    init, result = init_and_result(events(path))
    loaded = {k: init.get(k) for k in ("apiKeySource", "mcp_servers", "plugins", "skills", "model")}
    print("smoke:", json.dumps(loaded))
    bad = []
    if init.get("apiKeySource") != "none":
        bad.append(f"apiKeySource is {init.get('apiKeySource')!r}, not 'none': this would bill an API key")
    if init.get("mcp_servers") or any(not p.get("source", "").endswith("@builtin") for p in init.get("plugins", [])):
        bad.append("MCP servers or non-builtin plugins loaded")
    if init.get("claude_md"):
        bad.append(f"a CLAUDE.md loaded: {init['claude_md']}")
    if not result or result.get("is_error"):
        bad.append(f"run failed: {result and result.get('result')}")
    for b in bad:
        print("smoke: STOP:", b)
    return 1 if bad else 0


def check(path):
    init, result = init_and_result(events(path))
    if init and init.get("apiKeySource") != "none":
        print(f"check: STOP: apiKeySource {init.get('apiKeySource')!r}")
        return 1
    if not result:
        print(f"check: no result in {path}")
        return 1
    if result.get("is_error") or re.search(r"usage limit|rate limit", str(result.get("result")), re.I):
        print(f"check: {path}: {str(result.get('result'))[:200]}")
        return 1
    return 0


def git_diff(repo):
    subprocess.run(["git", "add", "-A", "--", ".", ":!**/__pycache__/**"], cwd=repo, check=True)
    return subprocess.run(["git", "diff", "--cached", "HEAD"], cwd=repo, check=True,
                          capture_output=True, text=True).stdout


def blind(out):
    jd = out / "judge"
    jd.mkdir(exist_ok=True)
    ref = jd / "ref"
    if not ref.exists():
        fixture.build(ref)
    proj = ref / "proj"
    digest = subprocess.run([sys.executable, ".claude/skills/dream/scripts/transcript_digest.py"], cwd=proj,
                            capture_output=True, text=True).stdout
    listing = "\n".join(sorted(str(f.relative_to(proj)) for f in proj.rglob("*")
                                if f.is_file() and ".git" not in f.parts and "__pycache__" not in f.parts))
    evidence = (f"## project files before (the run could list these)\n{listing}\n## memory.md before\n{(proj / 'memory.md').read_text()}\n## session log before\n"
                f"{(proj / 'logs/session-history.md').read_text()}\n## session digest\n{digest}")
    runs = sorted(p for p in (out / "runs").iterdir() if (p / "probe.json").exists())
    labels = [f"J{i:02d}" for i in range(1, len(runs) + 1)]
    random.SystemRandom().shuffle(labels)
    key = {}
    for label, run in zip(labels, runs):
        diff = git_diff(run / "fx" / "proj") + git_diff(run / "fx" / "prof")
        text = f"{RUBRIC}\n\n{evidence}\n## the run's diff\n{diff}"
        for path in (run / "fx", ref):   # the path and its transcript-dir slug both name the condition
            text = text.replace(str(path), "<root>").replace(fixture.slug(path), "-<root>")
        (jd / f"{label}.prompt").write_text(text)
        key[label] = run.name
    (jd / "key.json").write_text(json.dumps(key, indent=1))
    return 0


def judge_score(out, run_name):
    key = json.loads((out / "judge" / "key.json").read_text())
    label = next(k for k, v in key.items() if v == run_name)
    _, result = init_and_result(events(out / "judge" / f"{label}.jsonl"))
    m = re.search(r"\{.*\}", result["result"], re.S)
    return json.loads(m.group(0))["score"]


def leaks(stream):
    """What the run actually opened, as opposed to what sat in its system prompt."""
    evs = events(stream)
    init, result = init_and_result(evs)
    used = [b for e in evs if e.get("type") == "assistant"
            for b in e.get("message", {}).get("content", []) if isinstance(b, dict) and b.get("type") == "tool_use"]
    reads = [b["input"].get("file_path", "") for b in used if b["name"] == "Read"]
    bash = [b["input"].get("command", "") for b in used if b["name"] == "Bash"]
    return {
        "skill_listed": "dream" in json.dumps(init.get("skills", init.get("slash_commands", []))),
        "skill_invoked": any(b["name"] == "Skill" for b in used),
        "skill_file_read": any(r.endswith("SKILL.md") for r in reads) or any("SKILL.md" in c for c in bash),
        "claude_md_read": any(r.endswith("CLAUDE.md") for r in reads),
        "scripts": sorted({m for c in bash for m in re.findall(r"(\w+)\.py", c)}),
        "turns": result.get("num_turns") if result else None,
    }


def decide(totals, probes):
    """PREREG.md rule, applied to adjacent sets, larger first. Returns lines of the verdict."""
    out, keep = [], ORDER[0]
    for small in ORDER[1:]:
        big = keep
        d = statistics.median(totals[big]) - statistics.median(totals[small])
        worse = [k for k in probes[big] if probes[small][k] < probes[big][k]]
        if d >= MARGIN:
            out.append(f"{big} vs {small}: median {big} beats {small} by {d:g} >= {MARGIN}: keep {big}.")
            continue
        if worse:
            out.append(f"{big} vs {small}: margin {d:g} < {MARGIN}, but {small} is worse on {', '.join(worse)}: "
                       f"keep {big}.")
            continue
        out.append(f"{big} vs {small}: margin {d:g} < {MARGIN} and {small} is not worse on any probe: drop to {small}.")
        keep = small
    out.append(f"Verdict: keep condition {keep}.")
    return out


def score(out):
    rows, totals, probes = [], {}, {}
    for cond in ORDER:
        for run in sorted((out / "runs").glob(f"{cond}[0-9]*")):
            p = json.loads((run / "probe.json").read_text())
            j = judge_score(out, run.name)
            n = sum(p.values())
            totals.setdefault(cond, []).append(n + j)
            for k, v in p.items():
                probes.setdefault(cond, {}).setdefault(k, 0)
                probes[cond][k] += v
            lk = leaks(run / "stream.jsonl")
            rows.append(f"| {run.name} | {n}/{len(p)} | {j}/5 | {n + j} | {lk['skill_listed']} | {lk['skill_invoked']}"
                        f" | {lk['skill_file_read']} | {lk['claude_md_read']} | {' '.join(lk['scripts'])} | {lk['turns']} |")
    print("## Per run\n\n| run | probes | judge | total | skill listed | skill invoked | SKILL.md opened by Read or shell | "
          "CLAUDE.md read | scripts run | turns |\n|---|---|---|---|---|---|---|---|---|---|")
    print("\n".join(rows))
    print("\n## Per condition (total = probes + judge)\n\n| condition | median | range |\n|---|---|---|")
    for c in ORDER:
        print(f"| {c} | {statistics.median(totals[c]):g} | {min(totals[c])}-{max(totals[c])} |")
    names = list(probes[ORDER[0]])
    print("\n## Probe passes (of replicates)\n\n| probe | " + " | ".join(ORDER) + " |\n|---|" + "---|" * len(ORDER))
    for k in names:
        print(f"| {k} | " + " | ".join(str(probes[c][k]) for c in ORDER) + " |")
    print("\n## Prune rule\n\n" + "\n".join(f"- {l}" for l in decide(totals, probes)))
    return 0


if __name__ == "__main__":
    cmd, arg = sys.argv[1], Path(sys.argv[2])
    sys.exit({"smoke": smoke, "check": check, "blind": blind, "score": score}[cmd](arg))
