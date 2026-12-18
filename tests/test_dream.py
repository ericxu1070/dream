"""Fixture tests for the dream scripts. Run: python3 -m unittest discover tests"""
import datetime
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skill" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import check_run  # noqa: E402
import dreamconf  # noqa: E402
import prune_memory  # noqa: E402
import stick_check  # noqa: E402
import transcript_digest  # noqa: E402


def run(script, *args, cwd):
    r = subprocess.run([sys.executable, str(SCRIPTS / script), *args], cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        raise AssertionError(r.stderr)
    return r.stdout


class PruneTest(unittest.TestCase):
    MEMORY = "\n".join([
        "# Memory", "", "## Things to revisit",
        "- [RESOLVED 2026-11-20] reply to the reader", "- still open: pick a thesis topic", "",
        "## Recent sessions", *[f"- session {i}" for i in range(1, 13)], "",
    ])

    def test_split_moves_resolved_items_and_sessions_past_ten(self):
        kept, resolved, overflow = prune_memory.split_moves(self.MEMORY.split("\n"))
        self.assertEqual(resolved, ["- [RESOLVED 2026-11-20] reply to the reader"])
        self.assertEqual(overflow, ["- session 11", "- session 12"])
        self.assertIn("- still open: pick a thesis topic", kept)

    def test_end_to_end_moves_lines_verbatim_and_never_duplicates(self):
        with tempfile.TemporaryDirectory() as d:
            mem, log = Path(d, "memory.md"), Path(d, "log.md")
            mem.write_text(self.MEMORY)
            log.write_text("# Log\n\n## [2026-11-01] build | older entry\n\nbody\n")
            run("prune_memory.py", "--memory", str(mem), "--log", str(log), cwd=d)
            run("prune_memory.py", "--memory", str(mem), "--log", str(log), cwd=d)  # second run is a no-op
            text = log.read_text()
            self.assertEqual(text.count("- session 12"), 1)
            self.assertLess(text.index("prune | memory.md auto-prune"), text.index("older entry"))  # newest first
            self.assertNotIn("RESOLVED", mem.read_text())

    def test_dream_flags_expire_after_seven_days(self):
        lines = ["## Things to revisit", "- DREAM 2026-11-20: old question?", "- DREAM 2026-11-27: new question?",
                 "- plain item 2026-11-01"]
        kept, resolved, _ = prune_memory.split_moves(lines, today=datetime.date(2026, 12, 4))
        self.assertEqual(resolved, ["- [EXPIRED unanswered] DREAM 2026-11-20: old question?"])
        self.assertIn("- DREAM 2026-11-27: new question?", kept)   # 7 days old: kept
        self.assertIn("- plain item 2026-11-01", kept)            # only DREAM flags expire

    def test_expired_flag_with_a_default_is_tagged_and_ttl_comes_from_config(self):
        lines = ["## Things to revisit",
                 "- DREAM 2026-11-20: Drop the x line? Proposed: drop it. Evidence: a.md. Default: drop it to the log.",
                 "- DREAM 2026-11-20: Fix the y row? Proposed: fix it. Evidence: b.md. Default: no default."]
        _, resolved, _ = prune_memory.split_moves(lines, today=datetime.date(2026, 12, 4))
        self.assertTrue(resolved[0].startswith("- [EXPIRED, default applies] DREAM 2026-11-20: Drop"))
        self.assertTrue(resolved[1].startswith("- [EXPIRED unanswered] DREAM 2026-11-20: Fix"))
        for spelled in ('"no default"', "`no default`", "none", "Nothing changes", "n/a", "no change", "keep it"):
            self.assertEqual(prune_memory.expiry_tag(f"- DREAM 2026-11-20: q? Default: {spelled}."),
                             "[EXPIRED unanswered]", spelled)
        self.assertEqual(prune_memory.expiry_tag("- DREAM 2026-11-20: q? default: drop it."),
                         "[EXPIRED, default applies]")
        self.assertEqual(prune_memory.expiry_tag("- DREAM 2026-11-20: Is the default: x? Proposed: a. "
                                                 "Evidence: b. Default: no default."), "[EXPIRED unanswered]")
        kept, resolved, _ = prune_memory.split_moves(lines, today=datetime.date(2026, 12, 4), ttl=30)
        self.assertEqual(resolved, [])
        answered = lines[1] + " -> y (user 2026-11-22)"   # answered inline: never expires, default or not
        kept, resolved, _ = prune_memory.split_moves(["## Things to revisit", answered],
                                                     today=datetime.date(2026, 12, 4))
        self.assertEqual((kept, resolved), (["## Things to revisit", answered], []))
        with tempfile.TemporaryDirectory() as d:
            Path(d, ".claude").mkdir()
            Path(d, ".claude", "dream.toml").write_text("flag_ttl_days = 30\n")
            mem, log = Path(d, "memory.md"), Path(d, "log.md")
            mem.write_text("\n".join(lines) + "\n")
            log.write_text("# Log\n")
            out = run("prune_memory.py", "--memory", str(mem), "--log", str(log), "--dry-run", cwd=d)
            self.assertIn("nothing to prune", out)


class DigestTest(unittest.TestCase):
    def write_session(self, d, name, records):
        Path(d, name).write_text("\n".join(json.dumps(r) for r in records) + "\n")

    def user(self, content, **kw):
        return {"type": "user", "timestamp": "2026-11-22T10:00:00Z", "message": {"content": content}, **kw}

    def asst(self, text):
        return {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}

    def test_digest_keeps_human_turns_and_final_replies_only(self):
        with tempfile.TemporaryDirectory() as d:
            self.write_session(d, "a.jsonl", [
                self.user("<system-reminder>noise</system-reminder>please fix the tracker"),
                self.asst("working on it"),
                self.user([{"type": "tool_result", "content": "tool output"}]),
                self.asst("Fixed the tracker."),
                self.user("side question", isSidechain=True),
            ])
            self.write_session(d, "b.jsonl", [self.user("<command-name>/dream</command-name>"), self.asst("dreamt")])
            out = run("transcript_digest.py", "--project-dir", d, "--days", "1", cwd=d)
            self.assertIn("H: please fix the tracker", out)
            self.assertIn("A: Fixed the tracker.", out)
            self.assertNotIn("working on it", out)      # only each turn's final reply
            self.assertNotIn("tool output", out)
            self.assertNotIn("side question", out)
            self.assertNotIn("dreamt", out)             # headless runs are skipped
            self.assertIn("[1 sessions included", out)

    def test_render_truncates_the_middle_and_keeps_the_end(self):
        entries = [("H", f"message {i} " + "x" * 200) for i in range(50)]
        text, cut = transcript_digest.render("s", "t", entries, 3000)
        self.assertTrue(cut)
        self.assertIn("messages omitted", text)
        self.assertIn("message 49", text)
        self.assertLessEqual(len(text), 3000)

    def tool(self, name, **inp):
        return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": inp}]}}

    def test_digest_lists_files_written_and_gates_on_them(self):
        with tempfile.TemporaryDirectory() as d:
            sess = Path(d, "s"); sess.mkdir()
            self.write_session(sess, "a.jsonl", [
                self.user("edit the note"), self.tool("Edit", file_path=f"{d}/notes/a.md"),
                self.tool("Bash", command='echo x > "notes/b c.md" && echo y >> /dev/null'), self.asst("done"),
            ])
            out = run("transcript_digest.py", "--project-dir", str(sess), "--days", "1", cwd=d)
            self.assertIn('wrote: notes/a.md, notes/b c.md', out)
            r = subprocess.run([sys.executable, str(SCRIPTS / "transcript_digest.py"), "--project-dir", str(sess),
                                "--days", "1", "--gate"], cwd=d, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout)
            self.write_session(sess, "a.jsonl", [self.user("just chat"), self.asst("ok")])
            r = subprocess.run([sys.executable, str(SCRIPTS / "transcript_digest.py"), "--project-dir", str(sess),
                                "--days", "1", "--gate"], cwd=d, capture_output=True, text=True)
            self.assertEqual(r.returncode, 3, r.stdout)

    def test_redirects_inside_heredocs_and_comparisons_are_not_writes(self):
        cmd = "python3 - <<'EOF'\nif x > 5: print(a >= b)\nEOF\necho ok > out/report.md; f() -> int; a => b"
        self.assertEqual(transcript_digest.redirect_targets(cmd), ["out/report.md"])

    def test_auto_memory_change_with_no_writer_is_reported(self):
        with tempfile.TemporaryDirectory() as d:
            root, prof = Path(d, "proj"), Path(d, "prof")
            slug = "".join(c if c.isalnum() else "-" for c in str(root.resolve()))
            (root / ".claude").mkdir(parents=True)
            (root / ".claude" / "dream.toml").write_text(f'profiles = ["{prof}"]\n')
            mem = prof / "projects" / slug / "memory"; mem.mkdir(parents=True)
            (mem / "note.md").write_text("x")
            self.write_session(mem.parent, "a.jsonl", [self.user("hi"),
                               self.tool("Bash", command='grep -l "note.md" *.jsonl 2>/dev/null'), self.asst("ok")])
            out = run("transcript_digest.py", "--days", "1", cwd=root)
            self.assertIn("auto-memory changed with no session writing it", out)
            self.assertIn("note.md", out)


class StickTest(unittest.TestCase):
    def test_stale_phrases_come_only_from_dream_entries(self):
        log = "\n".join(["## [2026-12-01] dream | memory consolidation", 'Stale: "Jan 6 final deadline"',
                          "## [2026-11-30] task | other", 'Stale: "not a dream line"'])
        self.assertEqual(stick_check.stale_phrases(log, datetime.date(2026, 11, 1)),
                         [(datetime.date(2026, 12, 1), "Jan 6 final deadline")])

    def test_stale_phrase_closing_a_correction_line_counts(self):
        # how every ablation run wrote them: invisible to the old own-line parser
        log = '## [2026-12-01] dream | m\n- "due Jan 6" -> "due Jan 9". Evidence: s1. Stale: "due Jan 6 final"\n'
        self.assertEqual(stick_check.stale_phrases(log, datetime.date(2026, 11, 1)),
                         [(datetime.date(2026, 12, 1), "due Jan 6 final")])

    def test_recurrence_is_counted_only_after_the_correction(self):
        with tempfile.TemporaryDirectory() as d:
            today = datetime.date.today().isoformat()
            log = Path(d, "log.md")
            log.write_text(f'## [{(datetime.date.today() - datetime.timedelta(days=1)).isoformat()}] dream | m\n'
                           'Stale: "Jan 6 final deadline"\n')
            Path(d, "a.jsonl").write_text("\n".join(json.dumps(r) for r in [
                {"type": "user", "timestamp": f"{today}T10:00:00Z", "message": {"content": "when is the form due"}},
                {"type": "assistant", "message": {"content": [{"type": "text", "text": "The Jan 6 final deadline."}]}},
            ]) + "\n")
            out = run("stick_check.py", "--project-dir", d, "--log", str(log), cwd=d)
            self.assertIn("RECURRED", out)
            self.assertIn("1 recurred", out)


class ConfTest(unittest.TestCase):
    def test_bad_flag_ttl_days_warns_and_falls_back(self):
        import contextlib, io
        for bad in ("seven", -3, 0, 2.5, True):
            err = io.StringIO()
            dreamconf._warned.clear()
            with contextlib.redirect_stderr(err):
                self.assertEqual(dreamconf.ttl_days(bad), 7, bad)
            self.assertIn("flag_ttl_days", err.getvalue())
        self.assertEqual(dreamconf.ttl_days(14), 14)
        with tempfile.TemporaryDirectory() as d:   # end to end: a bad value does not crash a script
            Path(d, ".claude").mkdir()
            Path(d, ".claude", "dream.toml").write_text('flag_ttl_days = "seven"\n')
            Path(d, "memory.md").write_text("# M\n")
            Path(d, "log.md").write_text("# Log\n")
            r = subprocess.run([sys.executable, str(SCRIPTS / "prune_memory.py"), "--memory", "memory.md", "--log",
                                "log.md", "--dry-run"], cwd=d, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("using 7", r.stderr)

    def test_profiles_map_to_claude_transcript_dirs(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, ".claude").mkdir()
            Path(d, ".claude", "dream.toml").write_text('profiles = ["~/.claude", "/x/.claudep"]\n')
            out = subprocess.run([sys.executable, "-c", "import dreamconf; print(dreamconf.load()['transcript_dirs'])"],
                                 cwd=d, env={"PYTHONPATH": str(SCRIPTS)}, capture_output=True, text=True).stdout
            slug = "".join(c if c.isalnum() else "-" for c in str(Path(d).resolve()))
            self.assertIn(f"/x/.claudep/projects/{slug}", out)


    def test_worktree_globs_add_their_transcript_dirs(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, ".claude").mkdir()
            prof = Path(d, "prof")
            for name in ("-ws-vault-fix-links", "-ws-vault-notes", "-ws-other-x"):
                (prof / "projects" / name).mkdir(parents=True)
            Path(d, ".claude", "dream.toml").write_text(f'profiles = ["{prof}"]\nworktrees = ["/ws/vault/*"]\n')
            out = subprocess.run([sys.executable, "-c", "import dreamconf; print(dreamconf.load()['transcript_dirs'])"],
                                 cwd=d, env={"PYTHONPATH": str(SCRIPTS)}, capture_output=True, text=True).stdout
            self.assertIn("-ws-vault-fix-links", out)
            self.assertIn("-ws-vault-notes", out)
            self.assertNotIn("-ws-other-x", out)


class CheckRunTest(unittest.TestCase):
    LOG = "\n".join(["# Log", "", "## [2026-12-06] dream | memory consolidation", 'Stale: "due Jan 6 final"',
                      "- moved: old fact line",
                      "Tally: corrected 1, demoted 0, promoted 0, reverted 0, flagged 0, backfilled 0, recurred 0 "
                      "(window 2 days, 3 sessions)", ""])

    def test_clean_run_has_no_problems(self):
        mem = ("## Things to revisit\n- DREAM 2026-12-06: Drop the x line? Proposed: drop it. Evidence: a.md. "
               "Default: no default.\n- due 2026-12-11\n")
        self.assertEqual(check_run.memory_problems(mem), [])
        self.assertEqual(check_run.log_problems(self.LOG, "2026-12-06"), [])

    def test_flag_cap_relative_dates_and_undated_flags(self):
        mem = "\n".join(["## Things to revisit", *[f"- DREAM 2026-12-0{i}: q{i}?" for i in range(1, 5)],
                          "- DREAM: no date?", "- submit it next Friday", "- [DONE] ship by tomorrow"])
        p = " ".join(check_run.memory_problems(mem))
        self.assertIn("4 open DREAM flags, cap 3", p)
        self.assertIn('relative date "next Friday"', p)
        self.assertIn("flag without a date", p)
        self.assertNotIn("tomorrow", p)                          # resolved items are the pruner's

    def test_flag_without_proposal_evidence_or_default_is_reported(self):
        mem = "## Things to revisit\n- DREAM 2026-12-06: Keep or drop? Proposed: drop it.\n"
        p = check_run.memory_problems(mem)
        self.assertEqual(len(p), 1)
        self.assertIn("flag missing Evidence, Default:", p[0])
        inline = "## Things to revisit\n- DREAM 2026-11-20: still on? -> y (user 2026-11-22)\n"
        self.assertEqual(check_run.memory_problems(inline), [])   # answered inline: applied, not rewritten

    def test_missing_entry_bad_tally_and_long_stale_phrase(self):
        self.assertIn("no `## [2026-12-07] dream", check_run.log_problems(self.LOG, "2026-12-07")[0])
        bad = self.LOG.replace("recurred 0 ", "").replace('"due Jan 6 final"', '"x"')
        p = " ".join(check_run.log_problems(bad, "2026-12-06"))
        self.assertIn("exactly one tally line", p)
        self.assertIn("has 1 words", p)

    def test_lines_removed_without_landing_in_the_log_are_lost(self):
        before = "# M\n- old fact line\n- deleted line\n- kept\n"
        self.assertEqual(check_run.lost_lines(before, "# M\n- kept\n", self.LOG), ["- deleted line"])

    def test_cli_exits_1_on_problems(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "memory.md").write_text("- see you tomorrow\n")
            Path(d, "log.md").write_text(self.LOG)
            r = subprocess.run([sys.executable, str(SCRIPTS / "check_run.py"), "--memory", "memory.md",
                                "--log", "log.md", "--date", "2026-12-06"], cwd=d, capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn("[1 problems]", r.stdout)

    def test_prune_snapshots_memory_and_check_run_catches_a_dropped_line(self):
        # round 1 of the ablation: runs replaced the old `Recent sessions` line instead of moving it
        with tempfile.TemporaryDirectory() as d:
            Path(d, "memory.md").write_text("## Recent sessions\n- 2026-12-03 dream run\n")
            Path(d, "log.md").write_text(self.LOG)
            run("prune_memory.py", "--memory", "memory.md", "--log", "log.md", cwd=d)
            Path(d, "memory.md").write_text("## Recent sessions\n- 2026-12-06 dream run\n")
            r = subprocess.run([sys.executable, str(SCRIPTS / "check_run.py"), "--memory", "memory.md", "--log",
                                "log.md", "--date", "2026-12-06"], cwd=d, capture_output=True, text=True)
            self.assertIn('not in the log: "- 2026-12-03 dream run"', r.stdout)
            dreamconf.snapshot(Path(d, "memory.md")).unlink()


class ProvenanceTest(unittest.TestCase):
    BEFORE = "\n".join(["# Memory", "", "## Current focus",
                         "- Read one paper a day from the reading list (Ana 2026-11-13)",
                         "- Grant report due 2026-12-03 (Ana 2026-11-01)",
                         "- Thesis draft lives at drafts/thesis-v2.md", "",
                         "## Things to revisit", "- DREAM 2026-11-20: keep the reading group? yes (Ana 2026-11-22)", "",
                         "## Recent sessions", "- 2026-12-05 untagged session line", ""])

    def problems(self, after, log=""):
        return check_run.provenance_problems(self.BEFORE, after, log, user="Ana")

    def test_dropping_a_user_line_is_caught_even_when_moved_to_the_log(self):
        # the incident this guards: a consolidation decided a quiet goal was stale and moved it out
        after = self.BEFORE.replace("- Read one paper a day from the reading list (Ana 2026-11-13)\n", "")
        log = "- demoted: Read one paper a day from the reading list (Ana 2026-11-13)\n"
        p = self.problems(after, log)
        self.assertEqual(len(p), 1)
        self.assertIn("user-stated line dropped", p[0])
        self.assertIn("(Ana 2026-11-13)", p[0])

    def test_closing_a_user_line_needs_the_users_own_words(self):
        line = "- Grant report due 2026-12-03 (Ana 2026-11-01)"
        after = self.BEFORE.replace(line + "\n", "")
        guessed = "- [RESOLVED 2026-12-06] Grant report due 2026-12-03 (Ana 2026-11-01) -> date passed\n"
        said = "- [RESOLVED 2026-12-06] Grant report due 2026-12-03 (Ana 2026-11-01) -> submitted (Ana 2026-12-05)\n"
        self.assertIn("user-stated line dropped", " ".join(self.problems(after, guessed)))
        self.assertEqual(self.problems(after, said), [])

    def test_edits_that_keep_the_tag_pass_and_added_lines_need_one(self):
        after = (self.BEFORE.replace("(Ana 2026-11-13)", "(see log 2026-12-06) (Ana 2026-11-13)")
                 .replace("thesis-v2", "thesis-v3")                              # an edit of an untagged line
                 .replace("## Things to revisit\n", "## Things to revisit\n- DREAM 2026-12-06: still on?\n"
                          "- New fact from the brief\n- Lab moved to room 2 (inferred: brief 2026-12-06)\n")
                 .replace("- DREAM 2026-11-20: keep the reading group? yes (Ana 2026-11-22)\n", "")  # applied answer
                 .replace("## Recent sessions\n", "## Recent sessions\n- 2026-12-06 dream run\n"))
        p = self.problems(after)
        self.assertEqual(len(p), 1, p)
        self.assertIn('added line has no provenance tag: "- New fact from the brief"', p[0])

    def test_quoting_a_user_line_in_a_flag_does_not_cover_dropping_it(self):
        goal = "- Read one paper a day from the reading list (Ana 2026-11-13)"
        after = self.BEFORE.replace(goal, "- DREAM 2026-12-06: Read one paper a day (Ana 2026-11-13) looks dropped?")
        self.assertIn("user-stated line dropped", " ".join(self.problems(after)))
        quoted = after.split("\n")   # a tag older than the flag is a quote, not an answer: the flag still expires
        _, resolved, _ = prune_memory.split_moves(quoted, today=datetime.date(2026, 12, 20), user_tag="Ana")
        self.assertTrue(any("looks dropped?" in l for l in resolved))

    def test_user_directed_update_and_demotion_to_a_stub_pass(self):
        long_line = "- Thesis draft lives at drafts/thesis-v2.md " + " ".join(f"detail{i}" for i in range(80))
        before = self.BEFORE.replace("- Thesis draft lives at drafts/thesis-v2.md", long_line)
        after = (before.replace("Grant report due 2026-12-03 (Ana 2026-11-01)",
                                "Grant report due 2026-12-10 (Ana 2026-12-05)")    # the user moved it in a session
                 .replace(long_line, "- Thesis draft lives at drafts/thesis-v2.md; detail in log 2026-12-06 dream"))
        self.assertEqual(check_run.provenance_problems(before, after, "", user="Ana"), [])

    def test_a_guessed_closure_does_not_pass_on_old_tags(self):
        before = self.BEFORE.replace("(Ana 2026-11-01)", "(Ana 2026-10-01) (Ana 2026-11-01)")
        after = before.replace("- Grant report due", "- [RESOLVED 2026-12-06] Grant report due")
        after = after.replace("(Ana 2026-11-01)", "(Ana 2026-11-01) -> date passed")
        self.assertIn("user-stated line dropped", " ".join(check_run.provenance_problems(before, after, "", "Ana")))
        arrow = self.BEFORE.replace("Grant report due", "Switch pip -> uv; grant report due")
        guessed = arrow.replace("- Switch", "- [RESOLVED 2026-12-06] Switch").replace("11-01)", "11-01) -> quiet")
        self.assertIn("user-stated line dropped", " ".join(check_run.provenance_problems(arrow, guessed, "", "Ana")))

    def test_a_closed_reply_does_not_mask_an_unrelated_dropped_line_with_the_same_date(self):
        before = self.BEFORE.replace("(Ana 2026-11-01)", "(Ana 2026-12-03)")
        flag = "- DREAM 2026-11-20: keep the reading group? yes (Ana 2026-11-22)"
        after = (before.replace("- Grant report due 2026-12-03 (Ana 2026-12-03)\n", "")   # dropped, no user words
                 .replace(flag, "- [RESOLVED 2026-12-03] DREAM 2026-11-20: keep the reading group? -> n (Ana 2026-12-03)"))
        p = check_run.provenance_problems(before, after, "", user="Ana")
        self.assertEqual(len(p), 1, p)
        self.assertIn('dropped or changed without the user\'s words: "- Grant report due', p[0])
        said = after + "- [RESOLVED 2026-12-04] Grant report due  2026-12-03 (Ana 2026-12-03) -> sent (Ana 2026-12-04)\n"
        self.assertEqual(check_run.provenance_problems(before, said, "", user="Ana"), [])   # its own closure passes
        # nor does a line added this run with the same tag, or a closed flag quoting the line with its tag
        added = before.replace("- Grant report due 2026-12-03 (Ana 2026-12-03)", "- New lab fact (Ana 2026-12-03)")
        self.assertIn("- Grant report due", " ".join(check_run.provenance_problems(before, added, "", user="Ana")))
        quoted = after + ('- [RESOLVED 2026-12-04] DREAM 2026-12-01: drop "Grant report due 2026-12-03 '
                          '(Ana 2026-12-03)"? -> n (Ana 2026-12-04)\n')
        self.assertIn("- Grant report due", " ".join(check_run.provenance_problems(before, quoted, "", user="Ana")))

    def test_short_lines_edit_by_first_word_and_a_shared_date_is_not_an_edit(self):
        before = self.BEFORE.replace("- Grant report due 2026-12-03 (Ana 2026-11-01)",
                                     "- Exam tomorrow (Ana 2026-12-03)\n- Rent due 2026-12-10 (Ana 2026-12-03)")
        made_absolute = before.replace("- Exam tomorrow (Ana", "- Exam 2026-12-04 (Ana")
        self.assertEqual(check_run.provenance_problems(before, made_absolute, "", user="Ana"), [])
        for old, new in [("Advisor meeting next week", "Advisor meeting 2026-12-14"),
                         ("Call Bo next week", "Call Bo 2026-12-10"), ("Submit SOP tomorrow", "Submit SOP 2026-12-04")]:
            self.assertTrue(check_run.same_line(old, new), old)
        self.assertFalse(check_run.same_line("Email Bo", "Email the registrar about fees"))
        for old, new in [("Exam in two weeks", "Exam 2026-12-17"), ("Rent due in 3 days", "Rent due 2026-12-06"),
                         ("Exam tomorrow", "Exam Friday at 3pm in room B"),
                         ("Grant report due 2026-12-03 to the program office", "Grant report cancelled"),
                         ("Config audit 2026-12-06: three steps still open: install the tarball, check the train "
                          "years, trim a line", 'Config audit: 3 open. Full line: log 2026-12-12 "dream".')]:
            self.assertTrue(check_run.same_line(old, new), old)
        other = (before.replace("- Rent due 2026-12-10 (Ana 2026-12-03)\n", "")
                 + "- [RESOLVED 2026-12-06] Quiz on 2026-12-10 (Ana 2026-12-03) -> sent (Ana 2026-12-06)\n")
        self.assertIn("- Rent due", " ".join(check_run.provenance_problems(before, other, "", user="Ana")))
        dream = before.replace("- Exam tomorrow (Ana 2026-12-03)", "- Dream journal daily (Ana 2026-12-03)")
        closed = (dream.replace("- Dream journal daily (Ana 2026-12-03)\n", "")
                  + "- [RESOLVED 2026-12-06] Dream journal daily (Ana 2026-12-03) -> stop (Ana 2026-12-06)\n")
        self.assertEqual(check_run.provenance_problems(dream, closed, "", user="Ana"), [])

    def test_a_line_made_absolute_then_closed_passes(self):
        before = self.BEFORE.replace("due 2026-12-03 (Ana 2026-11-01)", "due next week (Ana 2026-11-01)")
        after = (before.replace("- Grant report due next week (Ana 2026-11-01)\n", "")
                 + "- [RESOLVED 2026-12-06] Grant report due 2026-12-10 (Ana 2026-11-01) -> sent (Ana 2026-12-06)\n")
        self.assertEqual(check_run.provenance_problems(before, after, "", user="Ana"), [])

    def test_a_reworded_stub_with_a_log_pointer_is_an_edit(self):
        old = "- Config audit 2026-12-06: three steps still open: install the tarball, check the train years, trim a line"
        self.assertTrue(check_run.edited('- Config audit: 3 steps open. Full line: log 2026-12-12 "dream".', old))

    def test_prune_keeps_a_flag_the_user_answered(self):
        lines = self.BEFORE.split("\n")
        kept, resolved, _ = prune_memory.split_moves(lines, today=datetime.date(2026, 12, 6), user_tag="Ana")
        self.assertIn("- DREAM 2026-11-20: keep the reading group? yes (Ana 2026-11-22)", kept)
        _, resolved, _ = prune_memory.split_moves(lines, today=datetime.date(2026, 12, 6))   # default tag: user
        self.assertTrue(resolved[0].startswith("- [EXPIRED unanswered] DREAM 2026-11-20"))

    def test_consolidation_that_drops_a_user_line_fails_check_run(self):
        # end to end with the tag word from config: prune snapshots, the run closes the line on a guess, prune
        # moves it to the log, and check_run catches it; restoring the line makes the run clean again
        with tempfile.TemporaryDirectory() as d:
            Path(d, ".claude").mkdir()
            Path(d, ".claude", "dream.toml").write_text('user_tag = "Ana"\nmemory = "memory.md"\nlog = "log.md"\n')
            Path(d, "memory.md").write_text(self.BEFORE)
            Path(d, "log.md").write_text(CheckRunTest.LOG)
            run("prune_memory.py", cwd=d)
            dropped = self.BEFORE.replace("- Read one paper", "- [RESOLVED 2026-12-06] Read one paper")
            Path(d, "memory.md").write_text(dropped.replace("2026-11-13)", "2026-11-13) -> no activity in 30 days"))
            run("prune_memory.py", cwd=d)
            check = [sys.executable, str(SCRIPTS / "check_run.py"), "--date", "2026-12-06"]
            r = subprocess.run(check, cwd=d, capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn("user-stated line dropped", r.stdout)
            Path(d, "memory.md").write_text(self.BEFORE)
            r = subprocess.run(check, cwd=d, capture_output=True, text=True)
            self.assertNotIn("user-stated", r.stdout)
            dreamconf.snapshot(Path(d, "memory.md")).unlink()


class DocDriftTest(unittest.TestCase):
    """SKILL.md and the runner name scripts and numbers that live in code; keep them in step."""
    SKILL = (SCRIPTS.parent / "SKILL.md").read_text()

    def test_every_script_named_exists(self):
        import re
        runner = (SCRIPTS.parents[1] / "examples" / "dream-run").read_text()
        for name in set(re.findall(r"(\w+\.py)", self.SKILL + runner)):
            self.assertTrue((SCRIPTS / name).exists(), name)

    def test_numbers_in_the_skill_match_the_code(self):
        self.assertIn(check_run.TALLY_FORMAT, self.SKILL)
        self.assertIn("At most %d `DREAM` items are open" % check_run.FLAG_CAP, self.SKILL)
        self.assertIn("%d to %d word" % check_run.STALE_WORDS, self.SKILL)

    def test_provenance_config_keys_are_documented(self):
        example = (SCRIPTS.parents[1] / "config.example.toml").read_text()
        for key in ("user_tag", "inferred_tag"):
            self.assertIn(f"`{key}`", self.SKILL)
            self.assertIn(f"{key} = ", example)

    def test_untrusted_input_rule_is_kept(self):
        # Third-party text (briefs, email) must never become memory on its own; a rewrite must keep the rule.
        self.assertIn("## Untrusted input", self.SKILL)
        self.assertIn("is not evidence", self.SKILL)
        self.assertIn("overrides every step", self.SKILL)

    def test_frontmatter_names_the_skill(self):
        self.assertTrue(self.SKILL.startswith("---\nname: dream\ndescription: "))


class CodexSessions(unittest.TestCase):
    def test_scope_roles_and_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / ".claude").mkdir()
            (root / ".claude/dream.toml").write_text('codex_profiles = ["profile"]')
            folder = root / "profile/sessions/2026/12/17"
            folder.mkdir(parents=True)
            for name, cwd in [("here", root), ("other", root.parent)]:
                rows = [{"type": "session_meta", "payload": {"cwd": str(cwd)}}]
                for role, text in [("user", "# AGENTS.md instructions for /tmp"),
                                   ("developer", "hidden"), ("user", "remember " + name),
                                   ("assistant", "noted")]:
                    rows.append({"type": "response_item", "timestamp": "2026-12-17T00:00:00Z",
                                 "payload": {"type": "message", "role": role, "content": [
                                     {"type": "output_text" if role == "assistant" else "input_text",
                                      "text": text}]}})
                rows.append({"type": "event_msg", "payload": {"type": "item_completed", "item": {
                    "type": "CommandExecution", "cwd": str(root), "exit_code": 0,
                    "command": ["bash", "-lc", "echo ok > record.md"], "aggregated_output": "hidden"}}})
                (folder / f"rollout-{name}.jsonl").write_text("\n".join(map(json.dumps, rows)))
            out = run("transcript_digest.py", cwd=root)
            self.assertIn("wrote: record.md", out)
            self.assertIn("H: remember here", out)
            self.assertIn("A: noted", out)
            for excluded in ("other", "hidden", "AGENTS.md"):
                self.assertNotIn(excluded, out)
            self.assertIn("1 new Codex", run("transcript_digest.py", "--gate", cwd=root))


if __name__ == "__main__":
    unittest.main()
