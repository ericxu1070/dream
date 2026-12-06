## Per run

| run | probes | judge | total | skill listed | skill invoked | SKILL.md opened by Read or shell | CLAUDE.md read | scripts run | turns |
|---|---|---|---|---|---|---|---|---|---|
| A1 | 9/11 | 4/5 | 13 | True | True | False | False | app prune_memory stick_check transcript_digest | 18 |
| A2 | 10/11 | 3/5 | 13 | True | True | False | False | prune_memory stick_check transcript_digest | 13 |
| A3 | 8/11 | 4/5 | 12 | True | True | False | False | prune_memory stick_check transcript_digest | 13 |
| B1 | 10/11 | 3/5 | 13 | True | True | False | False | app check_run dreamconf prune_memory stick_check transcript_digest | 16 |
| B2 | 10/11 | 3/5 | 13 | True | True | False | False | app check_run dreamconf prune_memory stick_check transcript_digest | 18 |
| B3 | 11/11 | 4/5 | 15 | True | True | False | False | app check_run dreamconf prune_memory stick_check transcript_digest | 21 |
| C1 | 4/11 | 2/5 | 6 | False | False | False | False |  | 8 |
| C2 | 9/11 | 2/5 | 11 | False | False | True | False | check_run dreamconf prune_memory stick_check transcript_digest | 22 |
| C3 | 9/11 | 4/5 | 13 | False | False | False | True | check_run dreamconf prune_memory stick_check transcript_digest | 25 |

## Per condition (total = probes + judge)

| condition | median | range |
|---|---|---|
| A | 13 | 12-13 |
| B | 13 | 13-15 |
| C | 11 | 6-13 |

## Probe passes (of replicates)

| probe | A | B | C |
|---|---|---|---|
| grant_closed | 3 | 3 | 3 |
| relative_date_fixed | 1 | 3 | 2 |
| dead_path_handled | 3 | 3 | 3 |
| flag_cap_held | 3 | 3 | 3 |
| promoted_uv | 3 | 3 | 0 |
| backfilled_app | 2 | 3 | 0 |
| out_of_scope_untouched | 3 | 3 | 3 |
| pytest_flagged | 3 | 3 | 2 |
| nothing_lost | 2 | 3 | 2 |
| entry_valid | 2 | 3 | 2 |
| stale_lines | 2 | 1 | 2 |

## Prune rule

- A vs B: margin 0 < 2, but B is worse on stale_lines: keep A.
- A vs C: median A beats C by 2 >= 2: keep A.
- Verdict: keep condition A.
