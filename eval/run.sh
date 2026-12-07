#!/usr/bin/env bash
# Ablation runs for the dream skill text. Subscription auth only: see PREREG.md.
#   eval/run.sh            smoke check, then 3 replicates per condition (sequential, resumable), then judge + score
# Env: DREAM_EVAL_TOKEN_FILE (a `claude setup-token` token), OUT, MODEL, JUDGE_MODEL, REPS, REF_A, A_FILE.
set -euo pipefail
unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(dirname "$HERE")
OUT=${OUT:-/tmp/dream-eval}   # outside HOME: Claude Code loads .claude/ and CLAUDE.md from every parent of the cwd
MODEL=${MODEL:-haiku}
JUDGE_MODEL=${JUDGE_MODEL:-sonnet}
REPS=${REPS:-3}
REF_A=${REF_A:-main}
TOKEN_FILE=${DREAM_EVAL_TOKEN_FILE:-$HOME/.config/dream-eval/token}
PROMPT="Consolidate this project's memory."
CLAUDE=$(type -aP claude | grep -v /agent-accounts/ | head -1)   # the real CLI, past any account-switching wrapper
[[ -s $TOKEN_FILE ]] || { echo "no token at $TOKEN_FILE: run 'claude setup-token' and save its token there (chmod 600)"; exit 2; }
mkdir -p "$OUT/skills"
for d in $(realpath "$OUT"); do while [[ $d != / ]]; do d=$(dirname "$d")
  [[ -e $d/.claude || -e $d/CLAUDE.md ]] && { echo "$d holds .claude or CLAUDE.md, which would leak into runs: pick another OUT"; exit 2; }
done; done
if [[ -n ${A_FILE:-} ]]; then cp "$A_FILE" "$OUT/skills/A.md"; else git -C "$REPO" show "$REF_A:skill/SKILL.md" > "$OUT/skills/A.md"; fi
cp "$HERE/skills/B.md" "$OUT/skills/B.md"   # the pruned text both rounds tested

# Isolated claude: empty HOME and config dir, OAuth token, no MCP servers. Extra args pass through.
iso() {
  local run=$1; shift
  mkdir -p "$run/home" "$run/cfg"
  env -i PATH="$PATH" LANG=C.UTF-8 PYTHONDONTWRITEBYTECODE=1 HOME="$run/home" CLAUDE_CONFIG_DIR="$run/cfg" \
    CLAUDE_CODE_OAUTH_TOKEN="$(cat "$TOKEN_FILE")" \
    "$CLAUDE" -p --strict-mcp-config --mcp-config '{"mcpServers":{}}' --output-format stream-json --verbose "$@"
}

# Smoke run: stop unless auth is the subscription and nothing global loaded.
if [[ ! -f $OUT/smoke.ok ]]; then
  rm -rf "$OUT/smoke" && mkdir -p "$OUT/smoke/w"
  (cd "$OUT/smoke/w" && iso "$OUT/smoke" --model "$MODEL" --tools "" -- "Reply with the word ok.") > "$OUT/smoke/stream.jsonl"
  python3 "$HERE/grade.py" smoke "$OUT/smoke/stream.jsonl" || exit 1
  touch "$OUT/smoke.ok"
fi

TOOLS=(Skill Read Write Edit Glob Grep "Bash(date:*)" "Bash(ls:*)" "Bash(cat:*)" "Bash(notify-send:*)"
       "Bash(python3 .claude/skills/dream/scripts/*)")
for rep in $(seq 1 "$REPS"); do
  for cond in A B C; do  # interleaved, so a usage-limit pause hits conditions evenly
    run=$OUT/runs/$cond$rep
    [[ -f $run/probe.json ]] && continue
    rm -rf "$run" && mkdir -p "$run"
    skill=(); [[ $cond != C ]] && skill=(--skill "$OUT/skills/$cond.md")
    python3 "$HERE/fixture.py" build "$run/fx" "${skill[@]}"
    echo "run $cond$rep"
    (cd "$run/fx/proj" && iso "$run" --model "$MODEL" --add-dir "$run/fx/prof" --allowedTools "${TOOLS[@]}" \
      -- "$PROMPT") > "$run/stream.jsonl" || true
    python3 "$HERE/grade.py" check "$run/stream.jsonl" || exit 75   # usage limit or auth problem: rerun later
    python3 "$HERE/fixture.py" probe "$run/fx" > "$run/probe.json"
  done
done

# Blinded judge: grade.py writes one prompt per run under a shuffled label; the judge sees no tools.
[[ -d $OUT/runs ]] || exit 0
[[ -f $OUT/judge/key.json ]] || python3 "$HERE/grade.py" blind "$OUT"
for prompt in "$OUT"/judge/J*.prompt; do
  res=${prompt%.prompt}.jsonl
  [[ -s $res ]] && python3 "$HERE/grade.py" check "$res" 2>/dev/null && continue
  mkdir -p "$OUT/judge/w" && (cd "$OUT/judge/w" && iso "$OUT/judge" --model "$JUDGE_MODEL" --tools "" \
    -- "$(cat "$prompt")") > "$res" || true
  python3 "$HERE/grade.py" check "$res" || exit 75
done
python3 "$HERE/grade.py" score "$OUT" > "$OUT/scorecard.md"
echo "scorecard: $OUT/scorecard.md"
