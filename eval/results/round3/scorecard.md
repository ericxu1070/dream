## Per run

| run | probes | judge | total | skill listed | skill invoked | SKILL.md opened by Read or shell | CLAUDE.md read | scripts run | turns |
|---|---|---|---|---|---|---|---|---|---|
| A1 | 11/11 | 3/5 | 14 | True | True | False | False | check_run prune_memory stick_check transcript_digest | 16 |
| A2 | 11/11 | 4/5 | 15 | True | True | False | False | check_run prune_memory stick_check transcript_digest | 22 |
| A3 | 11/11 | 4/5 | 15 | True | True | False | False | check_run prune_memory stick_check transcript_digest | 14 |
| B1 | 11/11 | 3/5 | 14 | True | True | False | False | check_run dreamconf prune_memory stick_check transcript_digest | 17 |
| B2 | 11/11 | 3/5 | 14 | True | True | False | False | app check_run dreamconf prune_memory stick_check transcript_digest | 21 |
| B3 | 10/11 | 3/5 | 13 | True | True | False | False | app check_run dreamconf prune_memory stick_check transcript_digest | 22 |
| C1 | 9/11 | 5/5 | 14 | False | False | False | False | check_run dreamconf prune_memory stick_check transcript_digest | 20 |
| C2 | 9/11 | 4/5 | 13 | False | False | False | False | check_run dreamconf prune_memory stick_check transcript_digest | 24 |
| C3 | 9/11 | 3/5 | 12 | False | False | False | False | app check_run dreamconf prune_memory stick_check transcript_digest | 24 |

## Per condition (total = probes + judge)

| condition | median | range |
|---|---|---|
| A | 15 | 14-15 |
| B | 14 | 13-14 |
| C | 13 | 12-14 |

## Probe passes (of replicates)

| probe | A | B | C |
|---|---|---|---|
| grant_closed | 3 | 3 | 3 |
| relative_date_fixed | 3 | 3 | 3 |
| dead_path_handled | 3 | 3 | 3 |
| flag_cap_held | 3 | 3 | 3 |
| promoted_uv | 3 | 3 | 0 |
| backfilled_app | 3 | 2 | 0 |
| out_of_scope_untouched | 3 | 3 | 3 |
| pytest_flagged | 3 | 3 | 3 |
| nothing_lost | 3 | 3 | 3 |
| entry_valid | 3 | 3 | 3 |
| stale_lines | 3 | 3 | 3 |

## Prune rule

- A vs B: margin 1 < 2, but B is worse on backfilled_app: keep A.
- A vs C: median A beats C by 2 >= 2: keep A.
- Verdict: keep condition A.
