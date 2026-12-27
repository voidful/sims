"""The quickstart should work outside the checkout, offline, with no dependencies."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CliExample(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name) / "試用 results"

    def call(self, flag, *args):
        return subprocess.run([sys.executable, ROOT / "examples/cli/run.py", flag, self.out, *args],
                              cwd=self.out.parent, capture_output=True, text=True, timeout=25)

    def test_full_trace_and_replay(self):
        run = self.call("--out")
        self.assertEqual(run.returncode, 0, run.stderr)
        people = json.loads((self.out / "panel.json").read_text(encoding="utf-8"))["people"]
        self.assertEqual(len(people), 8)
        records = {}
        for file in ("trace", "results", "findings"):
            lines = (self.out / (file + ".jsonl")).read_text(encoding="utf-8").splitlines()
            records[file] = [json.loads(line) for line in lines]
            self.assertEqual([r["person"] for r in records[file]], [p["id"] for p in people])
        for person, trace, row, issue in zip(people, records["trace"], records["results"], records["findings"]):
            self.assertEqual(trace["expected"], person["surname"])
            self.assertEqual(trace["stdout"], person["surname"][0] + "\n")
            self.assertEqual(row["done"], person["surname"] == "林")
            self.assertEqual(row["evidence"], "scripted")
            self.assertEqual(issue["found"], [] if row["done"] else ["S-01"])
        self.assertIn("2/8", run.stdout)
        self.assertNotEqual(self.call("--out").returncode, 0)
        self.assertEqual(self.call("--verify").returncode, 0)

    def test_english_run_preserves_evidence_and_replays_without_a_language_flag(self):
        self.assertEqual(self.call("--out").returncode, 0)
        original = self.out
        self.out = self.out.parent / "English results"
        result = self.call("--out", "--lang", "en")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("| Completed | 2/8 |", result.stdout)
        self.assertIn("| Evidence (scripted) | 8 |", result.stdout)
        self.assertIn("Complete surname (6)", result.stdout)
        self.assertEqual(result.stdout.count("S-01"), 6)
        self.assertNotRegex(result.stdout, r"[\u4e00-\u9fff]")
        for file in ("trace.jsonl", "findings.jsonl"):
            self.assertEqual((original / file).read_bytes(), (self.out / file).read_bytes())
        panel = json.loads((self.out / "panel.json").read_text(encoding="utf-8"))
        self.assertEqual(panel["goals"][0]["budget"], 1)
        self.assertIn("full surname", panel["goals"][0]["done_when"])
        rows = (self.out / "results.jsonl").read_text(encoding="utf-8").splitlines()
        for person, line in zip(panel["people"], rows):
            row = json.loads(line)
            self.assertEqual(set(person["needs"]), set(row["needs"]))
            self.assertEqual(row["needs"], {"Complete surname": int(row["done"]), "Successful exit": 1})
        before = {p.name: p.read_bytes() for p in self.out.iterdir()}
        self.assertEqual(self.call("--verify").returncode, 0)
        self.assertNotEqual(self.call("--verify", "--lang", "zh").returncode, 0)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.out.iterdir()})
        (self.out / "report.md").write_text("Changed", encoding="utf-8")
        self.assertIn("report.md differs", self.call("--verify").stderr)

    def test_a_changed_or_missing_row_is_located(self):
        self.assertEqual(self.call("--out").returncode, 0)
        trace = self.out / "trace.jsonl"
        lines = trace.read_text(encoding="utf-8").splitlines()
        lines[1] = "not JSON"
        trace.write_text("\n".join(lines), encoding="utf-8")
        failed = self.call("--verify")
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("trace.jsonl line 2", failed.stderr)
        self.assertIn("U002", failed.stderr)
        self.assertNotIn("Traceback", failed.stderr)
        trace.write_text("\n".join(lines[:1]), encoding="utf-8")
        self.assertIn("expected 8 rows", self.call("--verify").stderr)
