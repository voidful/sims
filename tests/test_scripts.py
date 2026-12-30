"""python3 -m unittest discover -s tests"""
import itertools
import json
import pathlib
import random
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import howmany  # noqa: E402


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

    def draw(self, cfg, *args):
        path = self.dir / "c.json"
        path.write_text(cfg if isinstance(cfg, str) else json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        return call("make_panel.py", path, "-o", self.dir / "p.json", "--force", *args)

    def make(self, cfg, *args):
        r = self.draw(cfg, *args)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads((self.dir / "p.json").read_text(encoding="utf-8"))

    def refused(self, cfg, expect, *args):
        r = self.draw(cfg, *args)
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn(expect, r.stderr)

    def example(self):
        return json.loads((ROOT / "assets/panel.example.json").read_text(encoding="utf-8"))

    def test_same_seed_same_people_and_new_seed_new_people(self):
        cfg = self.example()
        a, b, c = self.make(cfg), self.make(cfg), self.make(cfg, "--seed", "2")
        self.assertEqual(a, b)
        self.assertNotEqual(a["people"], c["people"])

    def test_without_a_size_every_possible_pair_appears_once(self):
        cfg = self.example()
        people = self.make(cfg)["people"]
        self.assertLess(len(people), 80)
        columns = {**cfg["axes"], "goal": [g["id"] for g in cfg["goals"]]}
        for a, b in itertools.combinations(columns, 2):
            missing = {(x, y) for x in columns[a] for y in columns[b]} - {(p[a], p[b]) for p in people}
            for x, y in missing:  # 只有規則排除的可以缺
                self.assertIn("只用鍵盤", (x, y))
                self.assertTrue(any(v.startswith("iP") for v in (x, y)), (a, x, b, y))

    def test_given_size_follows_the_weights(self):
        cfg = self.example()
        people = self.make(cfg, "--size", "200")["people"]
        self.assertEqual(len(people), 200)
        for axis, options in cfg["axes"].items():
            self.assertEqual({p[axis] for p in people}, set(options), axis)
        self.assertGreater(sum(p["access"] == "一般" for p in people), 100)

    def test_impossible_combinations_never_appear_even_after_a_lap(self):
        for lap in ("0", "1", "2", "3"):
            people = self.make(self.example(), "--lap", lap)["people"]
            self.assertFalse([p for p in people if p["access"] == "只用鍵盤" and p["device"].startswith("iP")], lap)
            cfg = {**self.small, "goals": [self.small["goals"][0], {**self.small["goals"][1], "keep_device": False}],
                   "exclude": [{"device": ["手錶"], "appearance": ["深色"]}]}
            people = self.make(cfg, "--size", "40", "--lap", lap)["people"]
            self.assertTrue(all(p["device"] == "手錶" for p in people if p["goal"] == "w"), lap)
            self.assertFalse([p for p in people if p["device"] == "手錶" and p["appearance"] == "深色"], lap)

    def test_contradicting_rules_are_reported(self):
        r = self.draw({**self.small, "exclude": [{"device": ["手機", "手錶", "桌機"]}]}, "--size", "10")
        self.assertEqual(r.returncode, 1)
        self.assertIn("警告", r.stderr)
        self.refused({**self.small, "exclude": [{"device": ["手機", "手錶", "桌機"]}]}, "互相矛盾")

    def test_lap_moves_devices_flips_looks_keeps_goals(self):
        before = self.make(self.small, "--size", "40")["people"]
        after = self.make(self.small, "--size", "40", "--lap", "2")["people"]
        self.assertTrue(all(a["goal"] == b["goal"] and a["appearance"] != b["appearance"] for a, b in zip(before, after)))
        self.assertTrue(all((a["device"] == b["device"]) == (a["goal"] == "w") for a, b in zip(before, after)))

    def test_deep_picks_are_distinct_people(self):
        self.assertEqual(len(set(self.make(self.example(), "--deep", "8")["deep"])), 8)

    def test_typos_in_rules_stop_the_draw(self):
        self.refused({**self.small, "exclude": [{"device": ["手表"]}]}, "手表")
        self.refused({**self.small, "exclude": [{"devcie": ["手錶"]}]}, "devcie")
        self.refused({**self.small, "goals": [{"id": "w", "say": "W", "only_if": {"device": ["手表"]}}]}, "手表")
        self.refused({**self.small, "device_groups": {"x": ["平板"]}}, "平板")

    def test_bad_numbers_and_structure_are_explained(self):
        self.refused({**self.small, "axes": {}}, "axes")
        self.refused({**self.small, "axes": {"goal": {"x": 1}}}, "goal")
        self.refused({**self.small, "axes": {"device": {"手機": -3}}}, "手機")
        self.refused({**self.small, "axes": {"device": {"手機": "3"}}}, "手機")
        self.refused({**self.small, "needs": {"快": 0}}, "快")
        self.refused({**self.small, "goals": [{"id": "a", "say": "A"}] * 2}, "重複")
        for size in ("0", "-5"):
            self.refused(self.small, "人數", "--size", size)

    def test_common_json_slips_name_the_file_and_line(self):
        self.refused('{\n "axes": {},\n}', "第 3 行")
        self.refused('{"axes": {}} // 註解', "c.json 第 1 行")
        self.assertEqual(self.draw("\ufeff" + json.dumps(self.small)).returncode, 0)

    def test_existing_files_are_not_overwritten(self):
        self.draw(self.small, "--size", "5")
        config, out = self.dir / "c.json", self.dir / "p.json"
        self.assertIn("已經存在", call("make_panel.py", config, "-o", out, "--size", "6").stderr)
        self.assertIn("同一個檔案", call("make_panel.py", config, "-o", config, "--force").stderr)
        self.assertEqual(call("make_panel.py", config, "-o", self.dir / "new" / "p.json").returncode, 0)

    def test_actors_validation_and_cards_export_keep_default_panels_unchanged(self):
        base = self.make(self.small, "--size", "4")
        self.assertNotIn("actors", base)
        with_actors = {
            **self.small,
            "product": "露營站",
            "actors": [{"id": "ORG-01", "kind": "organization", "name": "營區客服", "role": "退款處理", "summary": "處理申訴"}],
        }
        cards_path = self.dir / "personas.md"
        panel = self.make(with_actors, "--size", "4", "--deep", "2", "--cards", cards_path)
        self.assertEqual(panel["actors"][0]["id"], "ORG-01")
        md = cards_path.read_text(encoding="utf-8")
        self.assertIn("露營站 · 人物卡草稿", md)
        self.assertIn("ORG-01", md)
        self.assertIn("營區客服", md)
        self.assertEqual(md.count("根據：假設"), 2)
        self.refused({**self.small, "actors": "bad"}, "陣列")
        self.refused({**self.small, "actors": [{"id": "A"}, {"id": "A"}]}, "重複")
        self.refused({**self.small, "actors": [{"id": "A", "kind": "robot"}]}, "person 或 organization")


class Score(unittest.TestCase):
    def setUp(self):
        self.dir = pathlib.Path(tempfile.mkdtemp())
        self.rubric, self.panel = self.dir / "rubric.json", self.dir / "panel.json"
        self.rubric.write_text((ROOT / "assets/rubric.default.json").read_text(encoding="utf-8"), encoding="utf-8")
        self.write_panel()
        self.assertEqual(self.freeze().returncode, 0)

    def write_panel(self, n=20, budget=3, seed=1):
        people = [{"id": f"U{i:03d}", "goal": "g", "needs": ["不閃退", "能搜尋"]} for i in range(1, n + 1)]
        self.panel.write_text(json.dumps({"seed": seed, "goals": [{"id": "g", "say": "G", "budget": budget}], "people": people}), encoding="utf-8")

    def rows(self, product, n=20, need=1, evidence="operated", **more):
        return [{"product": product, "person": f"U{i:03d}", "done": True, "steps": 3,
                 "needs": {"不閃退": need, "能搜尋": need}, "evidence": evidence, **more} for i in range(1, n + 1)]

    def run_score(self, rows, *args):
        path = self.dir / "r.jsonl"
        path.write_text(rows if isinstance(rows, str) else "\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
        return call("score.py", "run", self.rubric, self.panel, path, "--ours", "我們", *args)

    def freeze(self, *panels):
        return call("score.py", "freeze", self.rubric, *(panels or [self.panel]))

    def refused(self, rows, expect):
        r = self.run_score(rows)
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn(expect, r.stderr)

    def verdict(self, ours, theirs):
        r = self.run_score(ours + theirs)
        self.assertEqual(r.returncode, 0, r.stderr)
        return next(x for x in r.stdout.splitlines() if x.startswith("| 對手 |") and "勝率" not in x)

    def few(self, n):
        """另外鎖一份 n 人的名單。"""
        self.write_panel(n)
        self.panel = self.panel.rename(self.dir / f"p{n}.json")
        self.assertEqual(self.freeze().returncode, 0)

    def test_refuses_without_a_lock(self):
        other = self.dir / "other.json"
        other.write_text(self.rubric.read_text(encoding="utf-8"), encoding="utf-8")
        r = call("score.py", "run", other, self.panel, self.rubric, "--ours", "我們")
        self.assertIn("還沒鎖定", r.stderr)

    def test_changing_the_rubric_after_locking_is_refused(self):
        self.assertEqual(self.run_score(self.rows("我們")).returncode, 0)
        self.rubric.write_text(self.rubric.read_text(encoding="utf-8").replace('"satisfied": 75', '"satisfied": 10'), encoding="utf-8")
        self.refused(self.rows("我們"), "拒絕計分")
        self.assertNotEqual(self.freeze().returncode, 0)

    def test_changing_the_panel_after_locking_is_refused(self):
        self.write_panel(budget=15)
        self.refused(self.rows("我們"), "拒絕計分")
        self.assertNotEqual(self.freeze().returncode, 0)

    def test_fresh_people_can_be_added_to_the_same_rubric(self):
        first, self.panel = self.panel, self.dir / "panel-seed2.json"
        self.write_panel(seed=2)
        self.assertEqual(self.freeze().returncode, 0)
        self.assertEqual(self.run_score(self.rows("我們")).returncode, 0)
        self.panel = first
        self.assertEqual(self.run_score(self.rows("我們")).returncode, 0)

    def test_bad_rubric_cannot_be_locked(self):
        for change in ('{"needs_share": 3}', "{}"):
            path = self.dir / f"bad{len(change)}.json"
            path.write_text(change, encoding="utf-8")
            r = call("score.py", "freeze", path, self.panel)
            self.assertNotEqual(r.returncode, 0)
            self.assertNotIn("Traceback", r.stderr)

    def test_untested_people_are_called_out(self):
        self.assertIn("還有 3 人沒測", self.run_score(self.rows("我們", 17)).stdout)

    def test_unreported_need_counts_as_missing_and_is_mentioned(self):
        out = self.run_score(self.rows("我們", needs={"不閃退": 1})).stdout
        self.assertIn("| 非常滿意 | 0 人 |", out)
        self.assertIn("20 筆沒有回報全部需求", out)

    def test_english_output_keeps_the_paired_counts_and_caller_labels(self):
        win = self.rows("我們") + self.rows("other", need=0)
        zh = self.run_score(win).stdout
        report = self.run_score(win, "--lang", "en")
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertIn("Simulated users 20", report.stdout)
        self.assertIn("| Completed | 20/20 | 20/20 |", report.stdout)
        self.assertIn("Significantly higher", report.stdout)
        self.assertIn("不閃退", report.stdout)
        def cells(text):
            return [line.split("|")[2:-2] for line in text.splitlines() if line.startswith("| other |")]
        self.assertEqual(len(cells(zh)), 1)
        self.assertEqual(cells(zh), cells(report.stdout))
        self.assertIn("exact paired sign test", report.stdout)
        self.assertNotIn("顯著勝出", report.stdout)

    def test_english_output_explains_incomplete_and_scripted_comparisons(self):
        def en(rows):
            report = self.run_score(rows, "--lang", "en")
            self.assertEqual(report.returncode, 0, report.stderr)
            return report.stdout
        partial = en(self.rows("我們", 2, needs={}) + self.rows("other"))
        self.assertIn("Untested cases (18)", partial)
        self.assertIn("Incomplete (2/20 pairs)", partial)
        self.assertIn("unreported needs (2)", partial)
        fixed = en(self.rows("我們") + self.rows("other", evidence="scripted"))
        self.assertIn("scripted cases are fixed", fixed)
        self.assertNotIn("exact paired sign test", fixed)
        public = en(self.rows("我們") + self.rows("other", evidence="public"))
        self.assertIn("other includes public or estimated evidence", public)
        self.assertNotIn("Significantly", public)
        self.assertIn("Mostly ties", en(self.rows("我們") + self.rows("other")))

    def test_unfinished_task_scores_nothing(self):
        out = self.run_score(self.rows("我們", done=False)).stdout
        self.assertIn("| 不滿意 | 20 人 |", out)
        self.assertIn("| 平均分數 | 0.0 |", out)

    def test_not_finishing_never_beats_finishing(self):
        self.assertIn("| 顯著落後 |", self.verdict(self.rows("我們", done=False), self.rows("對手", need=0)))

    def test_significance_needs_enough_people_who_differ(self):
        self.assertIn("| <0.001 | 顯著勝出 |", self.verdict(self.rows("我們"), self.rows("對手", need=0)))
        self.assertIn("| 0.062 | 多半平手（15/20） |", self.verdict(self.rows("我們"), self.rows("對手", 5, need=0) + self.rows("對手")[5:]))
        self.assertIn("| 0.031 | 顯著勝出，但 14/20 人沒差別 |", self.verdict(self.rows("我們"), self.rows("對手", 6, need=0) + self.rows("對手")[6:]))
        self.few(5)
        self.assertIn("| 0.062 | 樣本不足", self.verdict(self.rows("我們", 5), self.rows("對手", 5, need=0)))
        self.few(6)
        self.assertIn("| 0.031 | 顯著勝出 |", self.verdict(self.rows("我們", 6), self.rows("對手", 6, need=0)))

    def test_no_verdict_before_everyone_is_done(self):
        self.assertIn("| — | 還沒測完，先不判（19/20", self.verdict(self.rows("我們"), self.rows("對手", 19, need=0)))

    def test_missing_pairs_block_even_descriptive_verdicts(self):
        for kind in ("public", "scripted", "estimated"):
            with self.subTest(kind=kind):
                rows = self.rows("我們") + self.rows("other", 9, need=0, evidence=kind)
                zh = self.run_score(rows, "--sensitivity").stdout
                self.assertIn("還沒測完，先不判（9/20", zh)
                self.assertNotIn("看起來較好", zh)
                self.assertIn("other 還有 11 人沒測** U010、U011", zh)
                en = self.run_score(rows, "--lang", "en", "--sensitivity").stdout
                self.assertIn("Incomplete (9/20 pairs)", en)
                self.assertNotIn("Higher (", en)
                self.assertIn("| other | 9 | 0 | 0 | — | — | — | Incomplete", en)
                self.assertNotIn("Higher need totals", en)
                self.assertIn("other — untested cases (11)** U010, U011", en)

    def test_scripted_panels_skip_unused_intervals(self):
        self.write_panel(n=1200, seed=2)
        self.rubric = self.dir / "large.json"
        self.rubric.write_bytes((ROOT / "assets/rubric.default.json").read_bytes())
        self.assertEqual(self.freeze().returncode, 0)
        rows = self.rows("我們", 1200, evidence="scripted") + self.rows("other", 1200, evidence="scripted", need=0)
        self.assertEqual(self.run_score(rows).returncode, 0)

    def test_only_real_use_is_tested_for_significance(self):
        self.assertIn("| — | 看起來較好（對手不是全部實際操作過，不做檢定） |", self.verdict(self.rows("我們"), self.rows("對手", need=0, evidence="public")))
        scripted = self.verdict(self.rows("我們", evidence="scripted"), self.rows("對手", need=0, evidence="scripted"))
        self.assertIn("| — | 看起來較好（固定腳本跑的", scripted)

    def test_several_rivals_are_corrected_together(self):
        self.few(6)
        rows = self.rows("我們", 6) + self.rows("甲", 6, need=0) + self.rows("乙", 6)
        out = self.run_score(rows).stdout
        self.assertIn("| 0.062 | 樣本不足", out)  # 單獨比是 0.031，兩款一起比就不顯著
        self.assertIn("一次比 2 款，已校正", out)

    def test_higher_score_with_fewer_finishers_is_not_a_win(self):
        ours = self.rows("我們", 14) + self.rows("我們", done=False)[14:]
        self.assertIn("| 0.115 | 沒有顯著差異", self.verdict(ours, self.rows("對手", need=0)))
        self.few(100)
        ours = self.rows("我們", 80) + self.rows("我們", 100, done=False)[80:]
        self.assertIn("不算勝出", self.verdict(ours, self.rows("對手", 100, need=0)))

    def test_every_locked_panel_must_be_reported(self):
        self.few(30)
        self.assertIn("鎖過 2 份名單", self.run_score(self.rows("我們", 30) + self.rows("對手", 30, need=0)).stdout)

    def test_evidence_is_always_shown(self):
        self.assertIn("| 根據：推估 | 20 筆 |", self.run_score(self.rows("我們", evidence="estimated")).stdout)

    def test_stray_spaces_do_not_split_a_product(self):
        self.assertIn("| 顯著勝出 |", self.verdict(self.rows("我們 "), self.rows("對手", 10, need=0) + self.rows("對手 ", need=0)[10:]))

    def test_typos_and_wrong_types_stop_with_a_line_number(self):
        good = self.rows("我們", 1)[0]
        for change, expect in [({"needs": {"不會閃退": 1}}, "不會閃退"), ({"needs": {"不閃退": 80}}, "不閃退"), ({"needs": [1]}, "needs"),
                               ({"flags": ["dead-end"]}, "dead-end"), ({"flags": "error"}, "flags"), ({"done": "false"}, "done"),
                               ({"steps": "7"}, "steps"), ({"steps": -9}, "steps"), ({"evidence": "好像有"}, "evidence"),
                               ({"person": "U999"}, "沒有 U999"), ({"person": []}, "person"),
                               ({"product": "  "}, "product"), ({"product": None}, "product"),
                               ({"steps": 1.5}, "steps"), ({"steps": True}, "steps"), ({"note": {}}, "note"),
                               ({"evidence": {}}, "evidence"), ({"flags": [{}]}, "flags"),
                               ({"needs": []}, "needs"), ({"flags": ""}, "flags")]:
            self.refused([good, {**good, "person": "U002", **change}], expect)
            self.refused([good, {**good, "person": "U002", **change}], "第 2 行")
        self.refused([good, good], "重複")
        self.refused([{k: v for k, v in good.items() if k != "done"}], "少了 done")
        self.refused(json.dumps(good) + ",", "第 1 行")

    def test_report_never_overwrites_inputs(self):
        self.assertIn("同一個檔案", self.run_score(self.rows("我們"), "-o", self.dir / "r.jsonl", "--force").stderr)
        self.assertIn("同一個檔案", self.run_score(self.rows("我們"), "-o", self.rubric, "--force").stderr)
        mine = self.dir / "report.md"
        mine.write_text("我手寫的", encoding="utf-8")
        self.assertIn("已經存在", self.run_score(self.rows("我們"), "-o", mine).stderr)
        self.assertEqual(mine.read_text(encoding="utf-8"), "我手寫的")

    def test_sensitivity_checks_detect_flips_and_respect_evidence_and_goals(self):
        # Multi-goal panel: goal g1 (10 people) we beat rival on needs only (both finish);
        # goal g2 (10 people) both identical -> dropping g1 flips from significant win to ties!
        # Also completion-only flips to ties because both finish all 20!
        people = [
            {"id": f"U{i:03d}", "goal": "g1" if i <= 10 else "g2", "needs": ["不閃退", "能搜尋"]}
            for i in range(1, 21)
        ]
        self.panel = self.dir / "multi_goal.json"
        self.panel.write_text(json.dumps({
            "seed": 1,
            "goals": [{"id": "g1", "say": "G1", "budget": 3}, {"id": "g2", "say": "G2", "budget": 3}],
            "people": people,
        }), encoding="utf-8")
        self.assertEqual(self.freeze().returncode, 0)

        ours = self.rows("我們", 20, need=1)
        rival = self.rows("對手", 10, need=0) + self.rows("對手", 20, need=1)[10:]
        pub = self.rows("公開競品", 20, need=0, evidence="public")

        zh = self.run_score(ours + rival + pub, "--sensitivity")
        self.assertEqual(zh.returncode, 0, zh.stderr)
        self.assertIn("事後敏感度重算", zh.stdout)
        self.assertIn("只看有沒有做完", zh.stdout)
        self.assertIn("平手範圍加倍", zh.stdout)
        self.assertIn("拿掉任務 `g1`", zh.stdout)
        self.assertIn("拿掉任務 `g2`", zh.stdout)
        # Completion-only and dropping g1 both flip!
        self.assertIn("**翻盤**", zh.stdout)
        # Public rival is never marked as flip/hold
        pub_lines = [ln for ln in zh.stdout.splitlines() if ln.startswith("| 公開競品 | 只看有沒有做完")]
        self.assertEqual(len(pub_lines), 1)
        self.assertTrue(pub_lines[0].endswith("| — |"))

        en = self.run_score(ours + rival, "--sensitivity", "--lang", "en")
        self.assertEqual(en.returncode, 0, en.stderr)
        self.assertIn("Post-hoc sensitivity checks", en.stdout)
        self.assertIn("FLIPS", en.stdout)
        self.assertIn("holds", en.stdout)


class HowMany(unittest.TestCase):
    def test_maths_matches_known_values(self):  # 對照值來自 scipy.stats.binomtest
        for win, lose, p, low, high in ((5, 0, .0625, .4782, 1), (6, 0, .03125, .5407, 1), (8, 1, .03906, .5175, .9972),
                                        (12, 3, .03516, .5191, .9567), (20, 7, .01916, .5372, .8889)):
            self.assertAlmostEqual(howmany.sign_p(win, lose), p, 4)
            self.assertAlmostEqual(howmany.sign_p(lose, win), p, 4)
            for got, want in zip(howmany.interval(win, lose), (low, high)):
                self.assertAlmostEqual(got, want, 4)
        self.assertEqual(howmany.sign_p(0, 0), 1)
        self.assertEqual([round(p, 4) for p in howmany.holm([.01, .04, .03])], [.03, .06, .06])

    def test_planned_size_really_finds_the_gap_and_rarely_a_false_one(self):
        n, rng = howmany.pairs_needed(.5, .1), random.Random(1)

        def rate(better, worse, runs=4000):
            hits = 0
            for _ in range(runs):
                x = [rng.random() for _ in range(n)]
                hits += howmany.sign_p(sum(v < better for v in x), sum(better <= v < better + worse for v in x)) < .05
            return hits / runs
        self.assertEqual(n, 30)
        self.assertGreater(rate(.5, .1), .78)
        self.assertLess(rate(.3, .3), .06)

    def test_more_rivals_or_smaller_gaps_need_more_people(self):
        need = howmany.pairs_needed
        self.assertLess(need(.5, .1), need(.5, .1, 3))
        self.assertLess(need(.5, .1), need(.4, .1))
        self.assertIsNone(need(.12, .1))

    def test_empty_names_do_not_count_as_new_findings(self):
        for item in ["  ", None, {}, 7]:
            result = self.enough(["S-01"], [item])
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("第 2 行", result.stderr)
            self.assertIn("found", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def enough(self, *found):
        path = pathlib.Path(tempfile.mkdtemp()) / "f.jsonl"
        path.write_text("\n".join(json.dumps({"person": f"U{i}", "found": f}) for i, f in enumerate(found, 1)), encoding="utf-8")
        return call("howmany.py", "enough", path)

    def test_stop_only_when_the_last_two_bring_almost_nothing(self):
        first = [["a", "b"], ["b", "c"], ["c"], ["d"]]
        self.assertIn("再補 2 位", self.enough(*first).stdout)
        self.assertIn("可以停", self.enough(*first, ["a"], ["d", "b"]).stdout)
        self.assertIn("再加 2 位", self.enough(*first, ["a"], ["new"]).stdout)
        self.assertIn("可以停", self.enough(*first, ["a"], ["new"], ["a"], ["new"]).stdout)

    def test_bad_input_is_explained(self):
        for r, expect in ((self.enough("送出鍵"), "第 1 行"), (call("howmany.py", "compare", "--better", "50"), "一起給"),
                          (call("howmany.py", "compare", "--better", "10", "--worse", "50"), "大於"),
                          (call("howmany.py", "compare", "--better", "12", "--worse", "10"), "真人")):
            self.assertNotEqual(r.returncode, 0)
            self.assertNotIn("Traceback", r.stderr)
            self.assertIn(expect, r.stderr)


if __name__ == "__main__":
    unittest.main()
