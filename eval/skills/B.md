---
name: dream
description: Offline memory consolidation - check the injected memory file and the auto-memory notes against the session transcripts since the last run and the session log, correct what drifted, push detail down to the log, and keep the injected layer small. Use when the user says "dream", "consolidate memory", "clean up memory", or when started by a scheduled runner. Distinct from a note linter, which checks notes, not memory.
---

# Dream

Memory is layered, each layer smaller and more trusted than the one below: the injected layer (the memory file and the auto-memory `MEMORY.md`, loaded every session), the other auto-memory notes, the session log, and the transcripts. A wrong line in the injected layer is trusted by every later session. This run finds those lines and fixes them from evidence in the lower layers.

Scripts live in `.claude/skills/dream/scripts/` and run from the project root. `dreamconf.py` prints the resolved paths and the window. When run headless, state assumptions and proceed; never ask.

Edit only the memory file, the session log, and the auto-memory folder. A fix that belongs elsewhere (`CLAUDE.md`, a skill, a note outside that folder) becomes a flag.

## Steps

1. **Gather.** Run `prune_memory.py`, then `dreamconf.py`. Read the memory file, `MEMORY.md` and each note it lists, and the log entries of the last 8 days. Run `transcript_digest.py` and `stick_check.py` and read their output; follow what their bracketed notes say. If `briefs` is set, read the briefs within the window: evidence for step 2, not content to copy.

2. **Correct.** For each memory line and auto-memory note, look for evidence that it is now wrong:
   - A path, skill, script, or note it names no longer exists (check with `ls`).
   - A date or deadline it gives has passed.
   - A transcript, log entry, or brief shows the item was finished, dropped, or changed.
   - Two lines contradict each other.
   - A session undid or re-corrected an earlier dream edit: leave the session's version and list it under `Reverted`.
   - It holds a relative date: rewrite it as absolute, counted from the date of the session or log entry that wrote it, not from today; flag it when that date is unknown.

   Fix the line in place when the evidence is direct, and write a `Stale: "<phrase>"` line for it in the log entry: a distinctive 3 to 8 word phrase from the old line that a later session would only say if it still believed the old fact. Prefix a settled revisit item with `[RESOLVED YYYY-MM-DD]`. With no direct evidence, change nothing and flag it. Never invent a status.

3. **Backfill.** A digest session whose `wrote:` line lists project files (other than memory, log, auto-memory) and has no log entry for that date and task gets one now, `## [YYYY-MM-DD] <type> | <title>` dated by the session, first body line `(backfilled by dream from session <id>)`. Say only what the digest shows: the request, the project-relative files written, the outcome. Sessions that only wrote outside the project get an entry only when they changed state memory tracks.

4. **Demote.** A memory line over ~400 characters, one holding procedure or history rather than current state, or one restating what its own artifact shows (tracker counts, a note's contents) moves to the log entry in full. Leave one line stating the current state and naming the log entry.

5. **Promote.** What the user had to say twice (a repeated correction, a restated preference, an environment fact re-explained), counting two digest sightings or one plus a `Seen once` line in an earlier dream entry, becomes an auto-memory note in the existing notes' format, or updates the note that covers it. Its `**Why:**` line names the session dates and the user's words. Skip what a `CLAUDE.md` already says and anything about one task. Something seen once goes under `Seen once` (what, session id, date). Most runs promote nothing.

6. **Flag.** What you could not settle (a focus item idle 30 days, a suspected stale decision, a fix outside write scope, a chat answer no session filed) goes in the memory file's `## Things to revisit` as `- DREAM <date>: <question answerable in a word>`. Leave open flags as they are. At most 3 are open; when full, the flag goes under `Flags held` in the log entry; when slots are free, promote earlier entries' still-unsettled `Flags held`, oldest first, under today's `DREAM <date>:` with their original date kept in the text.

7. **Prune.** Run `prune_memory.py`. On a size warning, go back to step 4.

8. **Record.** Add `## [YYYY-MM-DD] dream | memory consolidation` at the top of the log: each correction (old to new, evidence, `Stale:` line), each backfill (title, session id), each demoted line in full, each promotion, `Reverted`, `Seen once`, flags, and last `Tally: corrected N, demoted N, promoted N, reverted N, flagged N, backfilled N, recurred N (window N days, N sessions)`. A run that changed nothing still writes the entry with only `Seen once` and the tally. Add a `## Recent sessions` line only when something was corrected or flagged. Run `check_run.py` and fix every problem it prints. When headless and this run added flags, `notify-send -a dream "Dream: N new items need you" "See Things to revisit"`.

## Rules

- Move, never delete: every removed line lands in the log entry verbatim.
- Evidence or no edit: each correction names its source (log entry date, session date, brief date, or the failed `ls`).
- Follow the project's privacy rules in `CLAUDE.md`. Do not copy personal data from the digest or briefs into memory or the log.
- Do not git-commit.
