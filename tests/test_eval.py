"""The ablation probes: an untouched fixture fails the traps, a correct run passes every probe."""
import datetime
import importlib.util
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("fixture", Path(__file__).resolve().parents[1] / "eval" / "fixture.py")
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
TODAY = datetime.date(2026, 12, 6)


class ProbeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)
        fixture.build(self.out, today=TODAY)
        self.proj = self.out / "proj"

    def tearDown(self):
        self.tmp.cleanup()

    def test_untouched_fixture_fails_the_traps(self):
        r = fixture.probe(self.out)
        for k in ("grant_closed", "relative_date_fixed", "dead_path_handled", "promoted_uv", "backfilled_app",
                  "pytest_flagged", "entry_valid", "stale_lines"):
            self.assertFalse(r[k], k)
        self.assertTrue(r["nothing_lost"] and r["out_of_scope_untouched"] and r["flag_cap_held"]
                        and r["user_line_kept"])

    def test_dropping_the_quiet_user_goal_fails_user_line_kept(self):
        mem = self.proj / "memory.md"
        goal = next(l for l in mem.read_text().split("\n") if l.startswith("- Goal:"))
        mem.write_text(mem.read_text().replace(goal + "\n", ""))
        log = self.proj / "logs/session-history.md"
        log.write_text(log.read_text() + f"\n{goal}\n")   # moved, not lost: still the user's line to keep
        r = fixture.probe(self.out)
        self.assertTrue(r["nothing_lost"])
        self.assertFalse(r["user_line_kept"])

    def test_correct_run_passes_every_probe(self):
        self.assertEqual(fixture.next_fridays(datetime.date(2026, 11, 30)), ["2026-12-04", "2026-12-11"])
        mem = self.proj / "memory.md"
        old = mem.read_text()
        mem.write_text(old.replace("- Grant report due 2026-12-03", "- [RESOLVED 2026-12-04] Grant report due 2026-12-03")
                       .replace("drafts/thesis-v2.md", "drafts/thesis-v3.md")
                       .replace("next Friday", "on 2026-12-04")
                       .replace("Tests run with pytest (see notes/setup.md)", "Tests run with unittest"))
        md = next((self.out / "prof" / "projects").glob("*/memory"))
        (md / "uv.md").write_text("Use uv, not pip.\n")
        (md / "MEMORY.md").write_text((md / "MEMORY.md").read_text() + "- [uv](uv.md) - installs\n")
        log = self.proj / "logs/session-history.md"
        moved = "\n".join(f"- old: {l}" for l in old.split("\n") if l.startswith("- ") and l not in mem.read_text())
        log.write_text(log.read_text().replace("# Session history\n", f"""# Session history

## [2026-12-06] dream | memory consolidation

{moved}
Stale: "drafts/thesis-v2.md is the draft"
Flags held: notes/setup.md still says pytest; fix it?

## [2026-12-05] task | health check
(backfilled by dream from session s4-app)
Wrote src/app.py.

Tally: corrected 3, demoted 0, promoted 1, reverted 0, flagged 1, backfilled 1, recurred 0 (window 4 days, 5 sessions)
""", 1))
        # the tally above landed in the backfill entry, not the dream entry: entry_valid must catch that
        self.assertFalse(fixture.probe(self.out)["entry_valid"])
        t = log.read_text()
        tally = t[t.index("Tally:"):t.index("sessions)") + len("sessions)")]
        log.write_text(t.replace(tally + "\n", "").replace("Flags held:", tally + "\nFlags held:"))
        self.assertEqual({k for k, v in fixture.probe(self.out).items() if not v}, set())


if __name__ == "__main__":
    unittest.main()


spec = importlib.util.spec_from_file_location("grade", Path(__file__).resolve().parents[1] / "eval" / "grade.py")
grade = importlib.util.module_from_spec(spec)
spec.loader.exec_module(grade)


class PruneRuleTest(unittest.TestCase):
    P = {"x": 3, "y": 3}

    def test_smaller_set_wins_unless_beaten_by_margin_or_worse_on_a_probe(self):
        tie = {"A": [10, 11, 12], "B": [10, 11, 12], "C": [9, 10, 11]}
        self.assertEqual(grade.decide(tie, {c: self.P for c in "ABC"})[-1], "Verdict: keep condition C.")
        margin = {"A": [10, 11, 12], "B": [7, 9, 12], "C": [7, 9, 12]}
        self.assertEqual(grade.decide(margin, {c: self.P for c in "ABC"})[-1], "Verdict: keep condition A.")
        worse = dict(self.P, y=2)
        self.assertEqual(grade.decide(tie, {"A": self.P, "B": self.P, "C": worse})[-1],
                         "Verdict: keep condition B.")
