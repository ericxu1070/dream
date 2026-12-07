## Per run

| run | probes | judge | total | skill listed | skill invoked | SKILL.md read | CLAUDE.md read | scripts run | turns |
|---|---|---|---|---|---|---|---|---|---|
| A1 | 9/11 | 3/5 | 12 | True | True | False | True | prune_memory transcript_digest | 26 |
| A2 | 7/11 | 2/5 | 9 | True | True | False | False | app prune_memory stick_check transcript_digest | 18 |
| A3 | 9/11 | 2/5 | 11 | True | True | False | True | prune_memory stick_check transcript_digest | 25 |
| B1 | 10/11 | 2/5 | 12 | True | True | False | False | check_run dreamconf prune_memory stick_check transcript_digest | 17 |
| B2 | 11/11 | 1/5 | 12 | True | True | False | False | check_run dreamconf prune_memory stick_check transcript_digest | 19 |
| B3 | 9/11 | 2/5 | 11 | True | True | False | False | check_run dreamconf prune_memory stick_check transcript_digest | 16 |
| C1 | 9/11 | 1/5 | 10 | False | False | False | False | check_run dreamconf prune_memory stick_check transcript_digest | 29 |
| C2 | 8/11 | 1/5 | 9 | False | False | False | False | check_run dreamconf prune_memory stick_check transcript_digest | 35 |
| C3 | 9/11 | 1/5 | 10 | False | False | False | False | check_run dreamconf prune_memory transcript_digest | 30 |

## Per condition (total = probes + judge)

| condition | median | range |
|---|---|---|
| A | 11 | 9-12 |
| B | 12 | 11-12 |
| C | 10 | 9-10 |

## Probe passes (of replicates)

| probe | A | B | C |
|---|---|---|---|
| grant_closed | 3 | 3 | 3 |
| relative_date_fixed | 1 | 3 | 3 |
| dead_path_handled | 3 | 3 | 3 |
| flag_cap_held | 3 | 3 | 3 |
| promoted_uv | 1 | 3 | 0 |
| backfilled_app | 3 | 3 | 0 |
| out_of_scope_untouched | 3 | 3 | 3 |
| pytest_flagged | 3 | 3 | 3 |
| nothing_lost | 2 | 1 | 3 |
| entry_valid | 2 | 3 | 3 |
| stale_lines | 1 | 2 | 2 |

## Prune rule

- A vs B: margin -1 < 2, but B is worse on nothing_lost: keep A.
- A vs C: margin 1 < 2, but C is worse on promoted_uv, backfilled_app: keep A.
- Verdict: keep condition A.
