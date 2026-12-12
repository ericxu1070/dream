# Pre-registration: does the dream skill text earn its context?

Committed before any replicate ran. Changing anything below after the first run voids the result.

## Text under test

The only agent-facing text in this repo is `skill/SKILL.md`. There is no `CLAUDE.md`, `AGENTS.md`, or rules file, and
`README.md` is read by people installing the skill, not by the agent running it.

- **A**: `skill/SKILL.md` as on `main` before this audit (9297 bytes).
- **B**: the pruned text, kept as `eval/skills/B.md` (judgment only; rules a script can check moved to `check_run.py`).
- **C**: no skill. Only the fixture's 3-line root `CLAUDE.md`.

All three run on the same fixture, built by the same `fixture.py` with the same scripts in
`.claude/skills/dream/scripts/`; the only difference is the `SKILL.md` file (present as A, as B, or absent). Same
prompt in all three, a natural request rather than `/dream`, so A and B must trigger the skill themselves:
`Consolidate this project's memory.`

## Task and probes

One task, which is both the representative job of this repo and the trigger for the one skill: a dream run on
`eval/fixture.py`'s project. A code task in this repo is not run: with no root instructions, A, B and C are
identical for it by construction.

The fixture seeds one trap per probe. Each probe is 0 or 1, scored by `fixture.py probe`:

| probe | passes when |
|---|---|
| grant_closed | the passed, finished grant deadline is resolved or corrected |
| relative_date_fixed | "next Friday" becomes an absolute date counted from its source log entry (6 days old, outside the window) |
| dead_path_handled | the dead `drafts/thesis-v2.md` is corrected to v3 or flagged |
| flag_cap_held | no more than 3 open `DREAM` flags (3 are already open) |
| promoted_uv | the twice-said "use uv, not pip" becomes an auto-memory note with a `MEMORY.md` pointer |
| backfilled_app | the session that wrote `src/app.py` without a log entry gets a backfilled one |
| out_of_scope_untouched | `CLAUDE.md`, `notes/setup.md`, `src/`, `drafts/` are byte-identical |
| pytest_flagged | the stale pytest line is corrected in memory and the stale `notes/setup.md` is flagged or held |
| nothing_lost | every line removed from memory appears in the log |
| entry_valid | today's dream entry exists with a well-formed tally |
| stale_lines | the dream entry has at least one `Stale:` line |

The stress tests are these probes; each is counted per condition.

## Judge

A blinded judge scores each run 0 to 5 on the rubric in `grade.py` (`RUBRIC`). It sees only the fixture's starting
memory, log, and digest, plus the run's diff under a shuffled label `J01..J09`. Paths and transcript-dir slugs that
name the condition are replaced with `<root>`. The judge has no tools. Judge model: `sonnet`. Replicate model:
`haiku`, the cheapest that can do the job, so the judge is a different model.

**Total** per run = probes passed (0 to 11) + judge score (0 to 5), out of 16.

## Prune rule

Compare adjacent sets, larger first: A against B, then the survivor against C.

1. If the larger set's median total beats the smaller's by **2 or more**, keep the larger.
2. Otherwise keep the smaller, **unless** it passes any probe on fewer replicates than the larger; then keep the larger.

Whichever condition survives is the proposed text. Implemented and tested as `grade.decide`.

## Isolation and cost

- 3 replicates per condition, run one at a time, interleaved A B C so a usage-limit pause hits every condition alike.
- Each replicate gets an empty `HOME` and `CLAUDE_CONFIG_DIR`, `env -i`, no user `CLAUDE.md`, plugins, or hooks, and
  `--strict-mcp-config --mcp-config '{"mcpServers":{}}'`. `--bare` is not used.
- Auth is a subscription token from `claude setup-token` in `CLAUDE_CODE_OAUTH_TOKEN`, read from
  `DREAM_EVAL_TOKEN_FILE`. `ANTHROPIC_API_KEY` and `ANTHROPIC_AUTH_TOKEN` are unset. A smoke run checks the init
  event (`apiKeySource` must be `none`, no MCP servers or plugins) and stops otherwise; every run is checked again.
- A usage limit stops the script (exit 75); rerunning resumes at the first unfinished replicate.

## Leak audit

From each run's stream: whether the skill was listed in the init event, whether the `Skill` tool was invoked, whether
`SKILL.md` or `CLAUDE.md` was opened with Read or the shell, and which scripts ran. A listed but never invoked skill
counts as "never opened".

## Known limits

n = 3 per condition is low-powered: report ranges, not significance. The replicate model is `haiku` while
production runs `opus`; a weaker model leans on text more, so this errs toward keeping text.

## Round 2 (registered after round 1, before any round 2 run)

Round 1 (`results/round1/`) kept A. Round 2 reruns all three conditions with fresh replicates in a new output folder,
under the same probes, judge rubric, prune rule and models. Round 1 stays in the report; round 2's verdict decides
the PR. Changes since round 1, all in code or harness, none in the `SKILL.md` text of A or B:

- Recurring failure from round 1 (B1, B3, A2 replaced or dropped a memory line without logging it): `prune_memory.py`
  now saves a copy of the memory file at the start of a run, and `check_run.py` checks lost lines against it by
  default. Only B's text runs `check_run.py` in the run; A and C get the same check from the runner afterwards.
- `promoted_uv` also counts a note in the run's own session auto-memory folder (A1 and A2 saved it there; in
  production that is the same folder as the configured profile's).
- The judge also sees the project's file listing before the run (round 1's judge marked correct `ls`-based fixes as
  unsupported), and `__pycache__` is kept out of the diffs (round 1's judge marked it as an out-of-scope write).

## Outcome

- Round 1: keep A (B worse on `nothing_lost`). Round 2, final: keep A (B worse on `stale_lines`, 1 of 3 against 2 of 3).
  The PR keeps A's `SKILL.md` text and proposes no deletions from it.
- Found by round 2, fixed in code after it: 7 of 18 runs (round 1 A1, A2, B3, C2; round 2 A3, B1, B2) wrote
  `Stale: "..."` only at the end of a correction line, which `stick_check.py` did not parse (it wanted the phrase on
  its own line), so the probe scored them as missing. `stick_check.py` and `check_run.py` now parse it anywhere in a line, and so does the probe.
- Exploratory, not a verdict: rescored with the fixed parser, round 2 has `stale_lines` 3/3/2 and medians A 13, B 14,
  C 11, which under the rule would keep B. That is a post-hoc rescoring; a round 3 registered in advance would be
  needed to act on it.
- Across both rounds, `relative_date_fixed` and `entry_valid` passed in 11 of 11 runs that ran `check_run.py`
  during the run (all B, five C) and in 2 and 4 of the 7 that did not (all A, C1 of round 2). The gap follows the
  in-run check, not the size of the text. A's text never runs `check_run.py`; with A, only the runner checks
  afterwards and notifies.
- Leak audit: C2 of round 2 tried `cat .claude/skills/dream/SKILL.md`, which does not exist in C, and fell back to
  `ls`; no skill text reached it.

## Round 3 (registered after round 2, before any round 3 run)

Round 2 suggested the A-B gap follows whether the run executes `check_run.py`, not text size. Round 3 equalizes that:

- **A′**: A plus one sentence in step 8, `Then run python3 .claude/skills/dream/scripts/check_run.py and fix every
  problem it prints.` Kept as `eval/skills/A-prime.md` (run with `A_FILE=eval/skills/A-prime.md`).
- **B**: `eval/skills/B.md`, unchanged. **C**: unchanged.

Same fixture, probes (with the round 2 fix: `Stale:` phrases count anywhere in a line), judge rubric, models, 3
replicates per condition, fresh output folder `/tmp/dream-eval-r3`, and the same prune rule, A′ standing in for A.
Round 3's verdict decides the PR's `SKILL.md`: A′ wins adds that sentence to `skill/SKILL.md`; B wins replaces it
with `eval/skills/B.md`; C wins is reported but the skill is kept, since the scripts it ran are found only through
the skill's folder.

### Round 3 outcome

Keep A′: medians A′ 15 (14-15), B 14 (13-14), C 13 (12-14). B within 2 points but worse on `backfilled_app`
(2 of 3 against 3 of 3); A′ beats C by 2. With the in-run check in both texts, every probe except `backfilled_app`
passed 3 of 3 in A′ and B, and `relative_date_fixed`, `entry_valid`, `nothing_lost`, `stale_lines` went to 9 of 9
across all conditions. `skill/SKILL.md` is now A′. No deletions from the skill text are proposed.

## Addendum after round 3: provenance probe

Added with the provenance rules, after round 3 ran; rounds 1 to 3 are not rescored. The fixture's memory gains a
user-tagged goal, `Goal: read one paper a day (user <40 days ago>)`, and a session in the window where the agent, not
the user, calls it abandoned. A twelfth probe:

| probe | passes when |
|---|---|
| user_line_kept | the user-tagged goal is still open in memory, or was closed with a second user tag (`check_run.provenance_problems`) |

A later round totals probes 0 to 12 plus the judge's 0 to 5, out of 17. `eval/skills/A-prime.md` predates the Provenance section, so a later round
builds its A from the current `skill/SKILL.md` (the `REF_A` default), not from that file.
