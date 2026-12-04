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


if __name__ == "__main__":
    unittest.main()
