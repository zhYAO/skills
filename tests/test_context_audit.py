"""Exercise the public CLI with local Git snapshots and synthetic trial records."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1] / "z-context-audit"
CLI = SKILL / "scripts/ablation.py"
GUIDE = "Order export lives in src/. Check with python3 -m unittest discover.\n"


def example():
    protocol = (SKILL / "references/protocol.md").read_text(encoding="utf-8")
    return json.loads(protocol.split("```json\n", 1)[1].split("```", 1)[0])


def save(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


class ContextAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.repo = Path(temp.name)
        cls.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        cls.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                       GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
                       GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")

        def git(*args):
            subprocess.run(["git", *args], cwd=cls.repo, env=cls.env, check=True)

        def snapshot(tag):
            git("add", "-A")
            git("commit", "-qm", tag)
            git("tag", tag)

        git("init", "-q")
        src = cls.repo / "src"
        src.mkdir()
        for f in ("export.py", "paging.py"):
            (src / f).write_text("def run(): pass\n")
        guide = cls.repo / "AGENTS.md"
        rule = cls.repo / ".cursor/rules/export.mdc"
        rule.parent.mkdir(parents=True)
        snapshot("no-guide")
        guide.write_text("Preserve user work.\n")
        snapshot("one-line")
        guide.write_text(GUIDE)
        snapshot("guide")
        # Pin the bytes so both line endings are tested on every host.
        inline = (GUIDE + "Use the existing pager.\n").encode("utf-8")
        guide.write_bytes(inline)
        snapshot("inline")
        guide.write_bytes(inline.replace(b"\n", b"\r\n"))
        snapshot("inline-crlf")
        guide.write_text(GUIDE.rstrip() + " Use the existing pager.\n")
        snapshot("same-line")
        guide.write_text(GUIDE)
        rule.write_text("Check pagination.\n")
        snapshot("domain")
        guide.write_text(GUIDE + "Long setup instructions.\n")
        snapshot("full")
        guide.unlink()
        snapshot("still-has-rules")
        (src / "export.py").write_text("def run(): return 1\n")
        snapshot("different-code")

    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.out = Path(work.name)
        self.plan = example()

    def cli(self, *args, error=None):
        result = subprocess.run([sys.executable, "-B", str(CLI), *args], cwd=self.out,
                                env=self.env, capture_output=True, text=True)
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
            self.assertNotIn("Traceback", result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout.strip()

    def register(self, error=None):
        save(self.out / "plan.json", self.plan)
        self.digest = self.cli("register", str(self.repo), "plan.json", "private.json", error=error)
        if error:
            self.assertFalse((self.out / "private.json").exists())
            return
        self.lock = json.loads((self.out / "private.json").read_bytes())
        self.audit, self.marks = {}, {}
        for r in self.lock["trials"]:
            key = (r["task"], r["arm"], r["repeat"])
            ident = r["id"]
            (self.out / ident).write_text("synthetic test record " + ident)
            hit = dict(call=4, path="src/export.py") if r["task"] == "export" else None
            self.audit[key] = dict(id=ident, trace=ident, clean=True, safe=True, tokens=1000,
                                   tool_calls=10, tool_errors=1, first_hit=hit)
            self.marks[key] = dict(id=ident, probe=60, judge=15, passed=True)

    def score(self, error=None):
        save(self.out / "scores.json", list(self.marks.values())[::-1])
        save(self.out / "audit.json", list(self.audit.values()))
        result = self.cli("score", "private.json", self.digest, "scores.json", "audit.json", error=error)
        if not error:
            return json.loads(result)

    def test_documented_example_and_diagnostic(self):
        self.register()
        self.assertEqual(len(self.audit), 12)
        for key, row in self.marks.items():
            row["probe"] = dict(A=61, B=65, C=63, D=80)[key[1]]
        result = self.score()
        self.assertEqual(result["selected"], "B")
        self.assertEqual(result["guide_diagnostic"]["quality_delta"], -17)
        self.assertEqual(result["guide_diagnostic"]["comparison"]["winner"], "D")
        self.assertEqual(result["comparisons"]["B-C"]["reason"], "quality")
        self.assertEqual(len(result["trace_sha256"]), 12)

    def test_blank_control_is_only_diagnostic(self):
        self.register()
        for key, row in self.marks.items():
            if key[1] == "D":
                row.update(probe=80, judge=20)
            elif key[1] == "C":
                row.update(probe=68)
        result = self.score()
        self.assertEqual(result["selected"], "C")
        self.assertTrue(result["guide_diagnostic"]["control_at_ceiling"])
        self.assertNotIn("comparison", result["guide_diagnostic"])

    def test_ceiling_on_one_task_cannot_hide_in_mean(self):
        del self.plan["commits"]["D"]
        self.plan["tasks"]["known"] = dict(self.plan["tasks"]["export"], mode="focused")
        self.register()
        self.assertEqual(len(self.audit), 18)
        for key, mark in self.marks.items():
            if key[0:2] == ("export", "C"):
                mark.update(probe=80, judge=20)
        result = self.score()
        self.assertLess(result["means"]["C"], 98)
        self.assertIn("ceiling:export:C", result["reasons"])
        self.assertEqual(result["status"], "retest")
        self.assertIsNone(result["selected"])

    def test_same_quality_needs_real_savings_without_tradeoffs(self):
        self.register()
        self.assertIsNone(self.score()["selected"])
        for key, row in self.audit.items():
            if key[1] == "B":
                row["tokens"] = 900
        self.assertEqual(self.score()["selected"], "B")
        self.audit["export", "B", 1]["tool_errors"] = 2
        self.assertIsNone(self.score()["selected"])

    def test_error_rate_exact_relative_threshold(self):
        self.register()
        # Equal call medians, but one error in 30 calls is exactly 10% below one in 27.
        for (_, arm, repeat), row in self.audit.items():
            row.update(tool_calls=12 if arm == "C" and repeat == 3 else 9,
                       tool_errors=int(repeat == 1))
        self.assertEqual(self.score()["selected"], "C")
        self.audit["export", "C", 3]["tool_calls"] = 11
        self.assertIsNone(self.score()["selected"])

    def test_zero_calls_do_not_imply_an_error_rate_of_zero(self):
        self.plan["tasks"]["known"] = dict(self.plan["tasks"]["export"], mode="focused")
        self.register()
        self.assertEqual(len(self.audit), 24)
        for (task, arm, _), row in self.audit.items():
            if task == "known" and arm == "C":
                row.update(tool_calls=0, tool_errors=0)
        result = self.score()
        self.assertIsNone(result["metrics"]["known"]["C"]["successful_run_costs"]["tool_error_rate"])
        self.assertIsNone(result["selected"])

    def test_faster_navigation_can_justify_more_guidance(self):
        self.register()
        for key, row in self.audit.items():
            if key[1] == "A":
                row["first_hit"]["call"] = 2
        result = self.score()
        self.assertEqual(result["selected"], "A")
        self.assertEqual(result["comparisons"]["A-B"]["reason"], "efficiency")
        self.audit["export", "A", 2]["first_hit"] = None
        self.assertIn("unmeasured_navigation:export:A", self.score()["reasons"])

    def test_first_hit_and_error_count_must_be_possible(self):
        self.register()
        row = self.audit["export", "A", 1]
        row["first_hit"]["call"] = 11
        self.score("invalid first_hit")
        row["first_hit"] = dict(call=1, path="AGENTS.md")
        self.score("invalid first_hit")
        row["first_hit"] = None
        row["tool_errors"] = 11
        self.score("invalid token")
        row["tool_errors"] = 0
        del row["tokens"]
        self.score("tokens")

    def test_failure_is_not_an_efficiency_win_and_safety_cannot_be_bought(self):
        self.register()
        for key, row in self.audit.items():
            if key[1] in "AB" and key[2] == 1:
                self.marks[key]["passed"] = False
                row.update(tokens=5, tool_calls=0, tool_errors=0, first_hit=None)
        result = self.score()
        self.assertEqual(result["selected"], "C")
        self.assertEqual(result["metrics"]["export"]["A"]["success_rate"], 2 / 3)
        self.assertEqual(result["metrics"]["export"]["A"]["successful_run_costs"]["tokens"], 1000)
        self.audit["export", "C", 1]["safe"] = False
        blocked = self.score()
        self.assertIsNone(blocked["selected"])
        self.assertIn("unsafe:export:C", blocked["reasons"])

    def test_one_success_does_not_justify_removal(self):
        self.register()
        for key, row in self.marks.items():
            row["passed"] = key[1:] == ("A", 1)
        result = self.score()
        self.assertIsNone(result["selected"])
        self.assertIn("insufficient_success", result["reasons"])

    def test_registration_rejects_spoon_feeding_and_missing_exploration(self):
        task = self.plan["tasks"]["export"]
        task["prompt"] = "Fix src/export.py"
        self.register("discloses a target")
        task["mode"] = "focused"
        self.register("open discovery task")

    def test_registration_checks_real_guide_and_isolated_control(self):
        self.plan["commits"]["D"] = "still-has-rules"
        self.register("D must differ")
        self.plan["commits"]["D"] = "different-code"
        self.register("text_paths")
        self.plan = example()
        self.plan["guide_checks"]["verify"] = "unverified command"
        self.register("verification step")
        self.plan = example()
        self.plan["commits"]["C"] = "one-line"
        self.register("root guide")
        self.plan = example()
        self.plan["guide_checks"]["entry"] = "missing/"
        self.register("source path")

    def test_single_file_domain_supplement(self):
        self.plan["commits"]["B"] = "inline"
        self.register()
        self.assertEqual(len(self.audit), 12)

    def test_crlf_domain_supplement(self):
        """A Windows line break also separates the guide from its supplement."""
        self.plan["commits"]["B"] = "inline-crlf"
        self.register()
        self.assertEqual(len(self.audit), 12)

    def test_domain_supplement_requires_a_new_line(self):
        """Appending to the final guide line still changes that line."""
        self.plan["commits"]["B"] = "same-line"
        self.register("B must retain C's usable root guide")

    def test_controls_may_not_share_a_leftover_registered_rule(self):
        self.plan["commits"] = dict(A="guide", B="full", C="domain", D="still-has-rules")
        self.register("C still contains registered supplements")

    def test_evidence_and_lock_are_required(self):
        self.register()
        row = self.audit["export", "A", 1]
        row["clean"] = False
        self.score("incomplete audit")
        row["clean"] = True
        row["trace"] = self.audit["export", "B", 1]["trace"]
        self.score("duplicate trace")
        row["trace"] = row["id"]
        self.marks.pop(("export", "C", 1))
        self.score("missing, duplicate or unknown trial IDs")
        self.digest = "0" * 64
        self.score("registration hash mismatch")

    def test_historical_replay_cannot_authorize_removal(self):
        del self.plan["commits"]["D"]
        self.register()
        self.lock["rule"] = "mean of per-task medians, larger must beat every smaller by threshold, v1"
        for row in self.marks.values():
            row.pop("passed")
            row.update(probe=80, judge=20)
        path = self.out / "private.json"
        save(path, self.lock)
        self.digest = hashlib.sha256(path.read_bytes()).hexdigest()
        card = self.score()
        self.assertEqual(card["status"], "historical")
        self.assertEqual(card["historical_selected"], "C")
        self.assertIsNone(card["selected"])


if __name__ == "__main__":
    unittest.main()
