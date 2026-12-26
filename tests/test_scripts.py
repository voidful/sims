"""python3 -m unittest discover -s tests"""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def call(script, *args):
    return subprocess.run([sys.executable, ROOT / "scripts" / script, *map(str, args)], capture_output=True, text=True)


class Panel(unittest.TestCase):
    def setUp(self):
        self.dir = pathlib.Path(tempfile.mkdtemp())
        self.small = {
            "axes": {"device": {"手機": 3, "手錶": 1, "桌機": 1}, "appearance": {"淺色": 1, "深色": 1}},
            "goals": [{"id": "a", "say": "A", "weight": 3},
                      {"id": "w", "say": "W", "only_if": {"device": ["手錶"]}, "keep_device": True}],
        }

    def make(self, cfg, *args):
        path, out = self.dir / "c.json", self.dir / "p.json"
        path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        r = call("make_panel.py", path, "-o", out, *args)
        return r, json.loads(out.read_text(encoding="utf-8"))

    def example(self):
        return json.loads((ROOT / "assets/panel.example.json").read_text(encoding="utf-8"))

    def test_same_seed_same_people_and_new_seed_new_people(self):
        cfg = self.example()
        a, b, c = self.make(cfg)[1], self.make(cfg)[1], self.make(cfg, "--seed", "2")[1]
        self.assertEqual(a, b)
        self.assertNotEqual(a["people"], c["people"])

    def test_every_option_is_represented(self):
        cfg = self.example()
        people = self.make(cfg)[1]["people"]
        self.assertEqual(len(people), 200)
        for axis, options in cfg["axes"].items():
            self.assertEqual({p[axis] for p in people}, set(options), axis)

    def test_impossible_combinations_never_appear(self):
        people = self.make(self.example())[1]["people"]
        self.assertFalse([p for p in people if p["access"] == "只用鍵盤" and p["device"].startswith("iP")])
        people = self.make(self.small, "--size", "40")[1]["people"]
        self.assertTrue(all(p["device"] == "手錶" for p in people if p["goal"] == "w"))

    def test_contradicting_rules_are_reported(self):
        r, _ = self.make({**self.small, "exclude": [{"device": ["手機", "手錶", "桌機"]}]}, "--size", "10")
        self.assertEqual(r.returncode, 1)
        self.assertIn("警告", r.stderr)

    def test_lap_moves_devices_flips_looks_keeps_goals(self):
        before = self.make(self.small, "--size", "40")[1]["people"]
        after = self.make(self.small, "--size", "40", "--lap", "2")[1]["people"]
        self.assertTrue(all(a["goal"] == b["goal"] and a["appearance"] != b["appearance"] for a, b in zip(before, after)))
        self.assertTrue(all((a["device"] == b["device"]) == (a["goal"] == "w") for a, b in zip(before, after)))

    def test_deep_picks_are_distinct_people(self):
        panel = self.make(self.example(), "--deep", "8")[1]
        self.assertEqual(len(set(panel["deep"])), 8)


class Score(unittest.TestCase):
    def setUp(self):
        self.dir = pathlib.Path(tempfile.mkdtemp())
        self.rubric = self.dir / "rubric.json"
        self.rubric.write_text((ROOT / "assets/rubric.default.json").read_text(encoding="utf-8"), encoding="utf-8")
        self.panel = self.dir / "panel.json"
        people = [{"id": f"U{i:03d}", "goal": "g", "needs": ["不閃退", "能搜尋"]} for i in range(1, 21)]
        self.panel.write_text(json.dumps({"seed": 1, "goals": [{"id": "g", "say": "G", "budget": 3}], "people": people}), encoding="utf-8")

    def rows(self, product, n=20, need=1, evidence="operated", **more):
        return [{"product": product, "person": f"U{i:03d}", "done": True, "steps": 3,
                 "needs": {"不閃退": need, "能搜尋": need}, "evidence": evidence, **more} for i in range(1, n + 1)]

    def run_score(self, rows):
        path = self.dir / "r.jsonl"
        path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
        return call("score.py", "run", self.rubric, self.panel, path, "--ours", "我們")

    def freeze(self):
        return call("score.py", "freeze", self.rubric)

    def test_refuses_without_a_frozen_rubric_and_after_a_change(self):
        self.assertIn("還沒鎖定", self.run_score(self.rows("我們")).stderr)
        self.freeze()
        self.assertEqual(self.run_score(self.rows("我們")).returncode, 0)
        self.rubric.write_text(self.rubric.read_text(encoding="utf-8").replace('"satisfied": 75', '"satisfied": 10'), encoding="utf-8")
        self.assertIn("拒絕計分", self.run_score(self.rows("我們")).stderr)
        self.assertNotEqual(self.freeze().returncode, 0)

    def test_untested_people_are_called_out(self):
        self.freeze()
        self.assertIn("還有 3 人沒測", self.run_score(self.rows("我們", 17)).stdout)

    def test_unreported_need_counts_as_missing(self):
        self.freeze()
        rows = self.rows("我們")
        for r in rows:
            r["needs"] = {"不閃退": 1}
        self.assertIn("| 非常滿意 | 0 人 |", self.run_score(rows).stdout)

    def test_unfinished_task_is_never_satisfied(self):
        self.freeze()
        out = self.run_score(self.rows("我們", done=False)).stdout
        self.assertIn("| 非常滿意 | 0 人 |", out)
        self.assertIn("| 滿意 | 0 人 |", out)

    def test_win_needs_operated_evidence(self):
        self.freeze()
        won = self.run_score(self.rows("我們") + self.rows("對手", need=0)).stdout
        self.assertIn("| 勝出 |", won)
        guessed = self.run_score(self.rows("我們") + self.rows("對手", need=0, evidence="public")).stdout
        self.assertIn("推估勝出", guessed)
        self.assertIn("分不出勝負", self.run_score(self.rows("我們") + self.rows("對手")).stdout)

    def test_bad_rows_stop_the_run(self):
        self.freeze()
        self.assertIn("重複", self.run_score(self.rows("我們") + self.rows("我們", 1)).stderr)
        self.assertIn("evidence", self.run_score(self.rows("我們", evidence="好像有")).stderr)
        self.assertIn("沒有 U999", self.run_score([{**self.rows("我們", 1)[0], "person": "U999"}]).stderr)


if __name__ == "__main__":
    unittest.main()
