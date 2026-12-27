"""測試 world.py：長文本等距抽樣、時序記憶、變數注入、事後訪談、防捏造清理、屏障、稽核與 HTML 探索器。"""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import world  # noqa: E402


def call(script, *args):
    return subprocess.run([sys.executable, ROOT / "scripts" / script, *map(str, args)], capture_output=True, text=True)


class Sanitizer(unittest.TestCase):
    """對齊 MiroFish 的防捏造 tool_result 清理合約（含巢狀、屬性、未閉合與 JSON 工具包裹）。"""

    def test_strip_fake_tool_results_handles_standard_nested_unclosed_and_stray(self):
        self.assertEqual(
            world.strip_fake_tool_results("前文 <tool_result>假資料</tool_result> 後文"),
            "前文  後文",
        )
        self.assertEqual(
            world.strip_fake_tool_results('開頭<TOOL_RESULT id="1">外層<tool_result>內層</tool_result>尾</TOOL_RESULT>結尾'),
            "開頭結尾",
        )
        self.assertEqual(
            world.strip_fake_tool_results("正常內容\n<tool_result>沒關起來的捏造"),
            "正常內容",
        )
        self.assertEqual(
            world.strip_fake_tool_results("只有尾巴</tool_result>留下來"),
            "只有尾巴留下來",
        )
        self.assertEqual(world.strip_fake_tool_results(None), "")

    def test_unwrap_tool_call_text_extracts_content_and_strips_nested_fake_tags(self):
        wrapped = json.dumps({
            "tool_name": "reply_user",
            "arguments": {"content": "按鈕被蓋住 <tool_result>偽造結果</tool_result> 我根本點不到"},
        }, ensure_ascii=False)
        self.assertEqual(world.unwrap_tool_call_text(wrapped), "按鈕被蓋住  我根本點不到")
        broken_json = '{"tool_name": "say", "arguments": {"answer": "中途放棄了"'
        self.assertEqual(world.unwrap_tool_call_text(broken_json), "中途放棄了")
        plain = "一般文字不該被改壞"
        self.assertEqual(world.unwrap_tool_call_text(plain), plain)


class SampleDocuments(unittest.TestCase):
    def setUp(self):
        self.dir = pathlib.Path(tempfile.mkdtemp())

    def test_equidistant_sampling_covers_start_middle_and_end_within_cap(self):
        doc1 = self.dir / "reviews_a.txt"
        doc2 = self.dir / "reviews_b.txt"
        parts_a = [f"SECTION_A_{i:02d}: " + ("甲" * 700) + "\n\n" for i in range(12)]
        parts_b = [f"SECTION_B_{i:02d}: " + ("乙" * 700) + "\n\n" for i in range(12)]
        doc1.write_text("".join(parts_a), encoding="utf-8")
        doc2.write_text("".join(parts_b), encoding="utf-8")

        out_path = self.dir / "seed.md"
        r = call("world.py", "sample", doc1, doc2, "--max-chars", "5000", "--chunks", "6", "--chunk-size", "1200", "-o", out_path)
        self.assertEqual(r.returncode, 0, r.stderr)
        text = out_path.read_text(encoding="utf-8")
        self.assertLessEqual(len(text), 5000)
        self.assertIn("SECTION_A_00", text)
        self.assertIn("SECTION_B_11", text)
        self.assertIn("等距抽取", text)

        en = call("world.py", "sample", doc1, "--max-chars", "2500", "--chunks", "3", "--chunk-size", "1200", "--lang", "en")
        self.assertEqual(en.returncode, 0, en.stderr)
        self.assertIn("Seed Corpus Sample", en.stdout)
        self.assertLessEqual(len(en.stdout), 2500)


class WorldLifecycle(unittest.TestCase):
    def setUp(self):
        self.dir = pathlib.Path(tempfile.mkdtemp())
        self.world_path = self.dir / "world.json"
        self.panel_path = self.dir / "panel.json"
        self.rubric_path = self.dir / "rubric.json"
        self.rubric_path.write_text((ROOT / "assets/rubric.default.json").read_text(encoding="utf-8"), encoding="utf-8")
        self.panel = {
            "product": "山腳下露營",
            "seed": 1,
            "lap": 0,
            "goals": [{"id": "book", "say": "訂兩個帳篷", "budget": 5}],
            "deep": ["U001", "U002"],
            "people": [
                {"id": "U001", "device": "iPhone SE", "goal": "book", "needs": ["不閃退", "看得見價錢"]},
                {"id": "U002", "device": "桌機", "goal": "book", "needs": ["不閃退", "看得見價錢"]},
            ],
            "actors": [
                {"id": "ORG-SUPPORT", "kind": "organization", "name": "客服團隊", "role": "處理客訴與退款"},
            ],
        }
        self.panel_path.write_text(json.dumps(self.panel, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(call("score.py", "freeze", self.rubric_path, self.panel_path).returncode, 0)
        self.assertEqual(call("world.py", "init", self.world_path, "--product", "山腳下露營", "--goal", "檢查訂位流程").returncode, 0)

    def write_jsonl(self, name, rows):
        p = self.dir / name
        p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        return p

    def seed_round1(self):
        shots_dir = self.dir / "shots-r1"
        (shots_dir / "U001").mkdir(parents=True)
        (shots_dir / "U001" / "001.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        events_u1 = shots_dir / "U001" / "events.jsonl"
        events_u1.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in [
            {"event_type": "session_start", "timestamp": "2026-12-27T01:00:00Z", "person": "U001", "round": 1, "channel": "mobile", "url": "http://localhost/book"},
            {"event_type": "action", "timestamp": "2026-12-27T01:00:05Z", "person": "U001", "round": 1, "channel": "mobile", "step": 1,
             "url": "http://localhost/book", "actions": [{"name": "tapon", "args": ["確認訂位"]}],
             "notes": ["確認訂位 被「Cookie 橫條」蓋住了"], "js_errors": ["TypeError: null"], "blocked_submits": [],
             "screenshot": "shots-r1/U001/001.png", "patience_used": 2, "patience_limit": 2, "patience_exhausted": True},
            {"event_type": "session_end", "timestamp": "2026-12-27T01:00:10Z", "person": "U001", "round": 1, "channel": "mobile", "steps": 1, "crashed": False},
        ]) + "\n", encoding="utf-8")

        results_r1 = self.write_jsonl("results-r1.jsonl", [
            {"product": "山腳下露營", "person": "U001", "done": False, "steps": 1, "evidence": "operated", "note": "送出鍵被蓋住"},
            {"product": "山腳下露營", "person": "U002", "done": True, "steps": 4, "evidence": "operated", "note": "完成但價錢突然多了200"},
        ])
        findings_r1 = self.write_jsonl("findings-r1.jsonl", [
            {"person": "U001", "found": ["S-01", "S-02"]},
            {"person": "U002", "found": ["S-02", "S-03"]},
        ])
        r = call(
            "world.py", "ingest", self.world_path,
            "--panel", self.panel_path,
            "--rubric", self.rubric_path,
            "--events", shots_dir,
            "--results", results_r1,
            "--findings", findings_r1,
            "--actor", "ORG-OPS:organization:營區現場營運:核對超賣訂單",
            "--round", "1", "--channel", "mobile",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        return shots_dir, results_r1, findings_r1

    def test_idempotent_ingest_does_not_duplicate_records(self):
        shots_dir, results_r1, findings_r1 = self.seed_round1()
        first = json.loads(self.world_path.read_text(encoding="utf-8"))
        # Re-ingesting exact same artifacts must add 0 duplicates
        r = call(
            "world.py", "ingest", self.world_path,
            "--panel", self.panel_path, "--events", shots_dir,
            "--results", results_r1, "--findings", findings_r1,
            "--round", "1", "--channel", "mobile",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("events:+0", r.stdout)
        self.assertIn("results:+0", r.stdout)
        self.assertIn("findings:+0", r.stdout)
        second = json.loads(self.world_path.read_text(encoding="utf-8"))
        self.assertEqual(len(first["events"]), len(second["events"]))
        self.assertEqual(len(first["results"]), len(second["results"]))
        self.assertEqual(len(first["edges"]), len(second["edges"]))

    def test_temporal_panorama_tracks_false_fix_resolved_new_untested_absent_and_regression(self):
        self.seed_round1()
        # Round 2 revision claims S-01 and S-02 fixed
        r_inj = call(
            "world.py", "inject", self.world_path,
            "--round", "2", "--kind", "revision",
            "--summary", "v2 改版：調整 Cookie 橫條與隱藏費用",
            "--claims-fixed", "S-01,S-02",
            "--channel", "desktop",
        )
        self.assertEqual(r_inj.returncode, 0, r_inj.stderr)

        # Round 2: S-01 still appears (false_fix), S-02 genuinely resolved, S-03 marked untested, S-04 new in round
        findings_r2 = self.write_jsonl("findings-r2.jsonl", [
            {"person": "U001", "found": ["S-01", "S-04"]},
        ])
        r2 = call(
            "world.py", "ingest", self.world_path,
            "--findings", findings_r2,
            "--resolved", "S-02",
            "--untested", "S-03",
            "--round", "2", "--channel", "desktop",
        )
        self.assertEqual(r2.returncode, 0, r2.stderr)

        w2 = json.loads(self.world_path.read_text(encoding="utf-8"))
        st2 = world.compute_finding_states(w2)
        self.assertEqual(st2["S-01"]["status"], "false_fix")
        self.assertEqual(st2["S-02"]["status"], "resolved")
        self.assertEqual(st2["S-03"]["status"], "untested")
        self.assertEqual(st2["S-04"]["status"], "new_in_round")

        # Resolved finding edges become historical with invalid_at=round:2
        s2_edges = [e for e in w2["edges"] if e["relation"] == "REPORTED" and e["target"] == "finding:S-02"]
        self.assertTrue(s2_edges)
        self.assertTrue(all(e["status"] == "historical" and e["invalid_at"] == "round:2" for e in s2_edges))

        # Panorama output in zh & en + --active-only
        pan_zh = call("world.py", "panorama", self.world_path)
        self.assertEqual(pan_zh.returncode, 0, pan_zh.stderr)
        self.assertIn("沒修好", pan_zh.stdout)
        self.assertIn("本輪新出現", pan_zh.stdout)
        self.assertIn("修好了（歷史）", pan_zh.stdout)
        self.assertIn("跨渠道對照", pan_zh.stdout)

        pan_active = call("world.py", "panorama", self.world_path, "--active-only", "--lang", "en")
        self.assertEqual(pan_active.returncode, 0, pan_active.stderr)
        self.assertIn("False fix", pan_active.stdout)
        self.assertNotIn("Resolved (historical)", pan_active.stdout)

        # Round 3: S-02 regresses! S-01 finally resolved! S-04 absent_unverified!
        findings_r3 = self.write_jsonl("findings-r3.jsonl", [
            {"person": "U002", "found": ["S-02"]},
        ])
        r3 = call(
            "world.py", "ingest", self.world_path,
            "--findings", findings_r3,
            "--resolved", "S-01",
            "--round", "3", "--channel", "desktop",
        )
        self.assertEqual(r3.returncode, 0, r3.stderr)
        w3 = json.loads(self.world_path.read_text(encoding="utf-8"))
        st3 = world.compute_finding_states(w3)
        self.assertEqual(st3["S-02"]["status"], "regressed")
        self.assertEqual(st3["S-01"]["status"], "resolved")
        self.assertEqual(st3["S-04"]["status"], "absent_unverified")

        # Round 4 unrelated activity must keep S-01 resolved (not revert to false_fix!)
        r4 = call("world.py", "ingest", self.world_path, "--still-broken", "S-04", "--round", "4", "--channel", "desktop")
        self.assertEqual(r4.returncode, 0, r4.stderr)
        w4 = json.loads(self.world_path.read_text(encoding="utf-8"))
        st4 = world.compute_finding_states(w4)
        self.assertEqual(st4["S-01"]["status"], "resolved")
        self.assertEqual(st4["S-04"]["status"], "active")

    def test_behavior_overrides_contradictory_resolved_claim_in_same_round(self):
        self.seed_round1()
        call("world.py", "inject", self.world_path, "--round", "2", "--kind", "revision", "--summary", "宣稱修了", "--claims-fixed", "S-01")
        findings_r2 = self.write_jsonl("f2.jsonl", [{"person": "U001", "found": ["S-01"]}])
        call("world.py", "ingest", self.world_path, "--findings", findings_r2, "--resolved", "S-01", "--round", "2")
        st = world.compute_finding_states(json.loads(self.world_path.read_text(encoding="utf-8")))
        self.assertEqual(st["S-01"]["status"], "false_fix")

    def test_interview_brief_isolation_and_sanitized_ingestion(self):
        self.seed_round1()
        # Inject an event that affects ONLY U002 (must NOT leak to U001's brief)
        call("world.py", "inject", self.world_path, "--round", "2", "--kind", "social",
             "--summary", "U002 專屬秘密口碑", "--source-actor", "U001", "--affects", "U002")

        brief_u1 = call("world.py", "interview-brief", self.world_path, "--filter", "failed",
                        "--question", "哪一步讓你放棄？", "--json")
        self.assertEqual(brief_u1.returncode, 0, brief_u1.stderr)
        data = json.loads(brief_u1.stdout)
        self.assertEqual([b["person"] for b in data["briefs"]], ["U001"])
        prompt_u1 = data["briefs"][0]["prompt"]
        self.assertIn("U001", prompt_u1)
        self.assertIn("Cookie 橫條", prompt_u1)
        self.assertNotIn("U002 專屬秘密口碑", prompt_u1)
        self.assertNotIn("價錢突然多了200", prompt_u1)

        # Ingest interview containing fabricated <tool_result> and JSON tool wrapper
        iv_path = self.write_jsonl("interviews.jsonl", [
            {
                "person": "U001",
                "round": 1,
                "question": "哪一步讓你放棄？",
                "answer": json.dumps({"tool_name": "say", "arguments": {"content": "最後一步按不到送出鍵 <tool_result>假統計 99%</tool_result> 所以就關了"}}, ensure_ascii=False),
                "quotes": ["我點了兩次都沒反應 <tool_result>fake</tool_result>"],
            }
        ])
        r_iv = call("world.py", "ingest", self.world_path, "--interviews", iv_path, "--round", "1", "--channel", "mobile")
        self.assertEqual(r_iv.returncode, 0, r_iv.stderr)
        w = json.loads(self.world_path.read_text(encoding="utf-8"))
        self.assertEqual(len(w["interviews"]), 1)
        self.assertEqual(w["interviews"][0]["answer"], "最後一步按不到送出鍵  所以就關了")
        self.assertEqual(w["interviews"][0]["quotes"], ["我點了兩次都沒反應"])
        self.assertEqual(w["interviews"][0]["evidence"], "interview")

        # Trace separates behavioral evidence from interview opinion
        tr = call("world.py", "trace", self.world_path, "S-01")
        self.assertEqual(tr.returncode, 0, tr.stderr)
        self.assertIn("操作紀錄與截圖證據", tr.stdout)
        self.assertIn("事後訪談紀錄（模擬角色口述，非行為證據）", tr.stdout)
        self.assertIn("最後一步按不到送出鍵", tr.stdout)

        # Search, timeline, stats all work cleanly
        for cmd in (
            ("search", self.world_path, "Cookie"),
            ("timeline", self.world_path),
            ("stats", self.world_path),
            ("search", self.world_path, "Cookie", "--lang", "en"),
            ("timeline", self.world_path, "--lang", "en"),
            ("stats", self.world_path, "--lang", "en"),
        ):
            res = call("world.py", *cmd)
            self.assertEqual(res.returncode, 0, f"{cmd}: {res.stderr}")

    def test_barrier_blocks_incomplete_unclosed_or_tampered_and_passes_when_ready(self):
        self.seed_round1()
        # Still running -> barrier blocks
        b1 = call("world.py", "barrier", self.world_path, "--rubric", self.rubric_path, "--panel", self.panel_path)
        self.assertNotEqual(b1.returncode, 0)
        self.assertIn("completed", b1.stdout)

        # --allow-provisional exits 0 even while blocked
        b_prov = call("world.py", "barrier", self.world_path, "--rubric", self.rubric_path, "--panel", self.panel_path, "--allow-provisional")
        self.assertEqual(b_prov.returncode, 0, b_prov.stderr)

        # Mark completed -> passes!
        call("world.py", "ingest", self.world_path, "--status", "completed")
        b_ok = call("world.py", "barrier", self.world_path, "--rubric", self.rubric_path, "--panel", self.panel_path)
        self.assertEqual(b_ok.returncode, 0, b_ok.stdout + b_ok.stderr)
        self.assertIn("屏障通過", b_ok.stdout)

        # Unclosed session blocks barrier
        unclosed = self.write_jsonl("unclosed.jsonl", [
            {"event_type": "session_start", "timestamp": "2026-12-27T02:00:00Z", "person": "U002", "round": 2, "channel": "desktop"},
        ])
        call("world.py", "ingest", self.world_path, "--events", unclosed, "--round", "2", "--channel", "desktop")
        b_unclosed = call("world.py", "barrier", self.world_path, "--rubric", self.rubric_path, "--panel", self.panel_path)
        self.assertNotEqual(b_unclosed.returncode, 0)
        self.assertIn("未關閉", b_unclosed.stdout)

        # Tampered rubric after locking blocks barrier
        self.rubric_path.write_text(self.rubric_path.read_text(encoding="utf-8").replace('"satisfied": 75', '"satisfied": 10'), encoding="utf-8")
        b_tamper = call("world.py", "barrier", self.world_path, "--rubric", self.rubric_path, "--panel", self.panel_path)
        self.assertNotEqual(b_tamper.returncode, 0)
        self.assertIn("鎖定後曾被修改", b_tamper.stdout)

    def test_audit_catches_fabrication_broken_links_overclaims_and_passes_clean_report(self):
        self.seed_round1()
        call("world.py", "ingest", self.world_path, "--status", "completed")
        shot = self.dir / "shots-r1/U001/001.png"
        self.assertTrue(shot.exists())

        clean_report = self.dir / "clean.md"
        clean_report.write_text(
            "# 結論\n\n"
            "先不要可以上架了：這不是真人測試，不能說真人顯著比較喜歡。\n\n"
            "- S-01：U001 遇到送出鍵被蓋住 ![截圖](shots-r1/U001/001.png)\n"
            "- S-02：U001 與 U002 都遇到隱藏費用\n"
            "- S-03：U002 看到取消規定矛盾\n",
            encoding="utf-8",
        )
        ok = call("world.py", "audit", self.world_path, clean_report, "--strict")
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

        bad_report = self.dir / "bad.md"
        bad_report.write_text(
            "# 假報告\n\n"
            "5 位使用者都滿意，可以直接說可以上架了，真人顯著比較喜歡我們。\n"
            "<tool_result>偽造工具輸出</tool_result>\n"
            "U999 發現了 S-99，證據見 ![缺圖](shots-r1/U001/missing.png)\n",
            encoding="utf-8",
        )
        bad = call("world.py", "audit", self.world_path, bad_report, "--strict")
        self.assertNotEqual(bad.returncode, 0)
        for token in ("<tool_result>", "U999", "S-99", "missing.png", "使用者都滿意", "真人偏好", "尚未解決的問題未出現"):
            self.assertIn(token, bad.stdout)

    def test_audit_recognizes_descriptive_finding_names(self):
        f = self.write_jsonl("desc.jsonl", [{"person": "U001", "found": ["送出鍵被蓋住"]}])
        call("world.py", "ingest", self.world_path, "--findings", f, "--status", "completed")
        rep = self.dir / "desc_report.md"
        rep.write_text("# 報告\n\nU001 遇到「送出鍵被蓋住」。\n", encoding="utf-8")
        r = call("world.py", "audit", self.world_path, rep, "--strict")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_export_html_escapes_script_breakout_and_renders_offline(self):
        self.seed_round1()
        call("world.py", "inject", self.world_path, "--round", "2", "--kind", "revision",
             "--summary", "</script><script>alert(1)</script>", "--claims-fixed", "S-01,S-02")
        f2 = self.write_jsonl("f2_exp.jsonl", [{"person": "U001", "found": ["S-01"]}])
        call("world.py", "ingest", self.world_path, "--findings", f2, "--resolved", "S-02", "--round", "2")
        rep = self.dir / "rep.md"
        rep.write_text("# Report\n\n</script><img src=x onerror=alert(1)>\n", encoding="utf-8")
        html_out = self.dir / "explorer.html"
        r = call("world.py", "export-html", self.world_path, "--report", rep, "-o", html_out)
        self.assertEqual(r.returncode, 0, r.stderr)
        content = html_out.read_text(encoding="utf-8")
        self.assertIn("<!doctype html>", content)
        self.assertNotIn("http://cdn", content.lower())
        self.assertNotIn("https://cdn", content.lower())
        # Embedded JSON must escape closing script tags so payloads cannot break out
        self.assertNotIn("</script><script>alert(1)", content)
        self.assertIn("<\\/script>", content)
        # Priority order places false_fix ahead of resolved, and dark mode defines --accent-fg
        self.assertIn("--accent-fg:#0c1710", content)
        self.assertIn('role="tablist"', content)
        self.assertLess(content.index('"status": "false_fix"'), content.index('"status": "resolved"'))

    def test_iter_regressions_validation_trace_filtering_barrier_warn_and_angle_links(self):
        # 1. sample preserves start & end even under tight --max-chars and rejects overlap >= chunk_size
        big = self.dir / "big.txt"
        big.write_text("BEGIN" + "".join(f"CHUNK{i:02d}" + "x" * 490 for i in range(12)) + "FINALEND", encoding="utf-8")
        tight = call("world.py", "sample", big, "--max-chars", "1000", "--chunks", "24", "--chunk-size", "400", "--overlap", "0")
        self.assertEqual(tight.returncode, 0, tight.stderr)
        self.assertLessEqual(len(tight.stdout), 1000)
        self.assertIn("BEGIN", tight.stdout)
        self.assertIn("FINALEND", tight.stdout)
        bad_ov = call("world.py", "sample", big, "--chunk-size", "400", "--overlap", "400")
        self.assertNotEqual(bad_ov.returncode, 0)
        self.assertNotIn("Traceback", bad_ov.stderr)

        # 2. ingest rejects string or boolean round with clean error (no Traceback)
        for bad_val in ("abc", True, 0):
            ev = self.write_jsonl(f"bad_r_{bad_val}.jsonl", [{"event_type": "action", "person": "U001", "round": bad_val}])
            r = call("world.py", "ingest", self.world_path, "--events", ev)
            self.assertNotEqual(r.returncode, 0)
            self.assertNotIn("Traceback", r.stderr)

        # 3. search rejects blank query and non-positive --limit
        for args in (("search", self.world_path, "   "), ("search", self.world_path, "foo", "--limit", "0")):
            r = call("world.py", *args)
            self.assertNotEqual(r.returncode, 0)
            self.assertNotIn("Traceback", r.stderr)

        # 4. trace on a specific finding excludes CLAIMS_FIXED edges targeting other findings
        self.seed_round1()
        call("world.py", "inject", self.world_path, "--round", "2", "--kind", "revision",
             "--summary", "修 S-01 與 S-02", "--claims-fixed", "S-01,S-02")
        tr = call("world.py", "trace", self.world_path, "S-01")
        self.assertEqual(tr.returncode, 0, tr.stderr)
        self.assertIn("`finding:S-01`", tr.stdout)
        self.assertNotIn("`finding:S-02`", tr.stdout)

        # 5. barrier warns when browser events contain actor IDs not in panel.json
        extra_ev = self.write_jsonl("extra.jsonl", [
            {"event_type": "session_start", "timestamp": "2026-12-27T01:00:00Z", "person": "U999_TYPO", "round": 1, "channel": "web"},
            {"event_type": "session_end", "timestamp": "2026-12-27T01:00:01Z", "person": "U999_TYPO", "round": 1, "channel": "web", "steps": 0, "crashed": False},
        ])
        call("world.py", "ingest", self.world_path, "--events", extra_ev, "--status", "completed")
        br = call("world.py", "barrier", self.world_path, "--rubric", self.rubric_path, "--panel", self.panel_path)
        self.assertEqual(br.returncode, 0, br.stdout + br.stderr)
        self.assertIn("[WARN]", br.stdout)
        self.assertIn("U999_TYPO", br.stdout)

        # 6. audit handles angle-bracket relative paths with spaces
        (self.dir / "shot 1.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        rep = self.dir / "space_link.md"
        rep.write_text("# Report\n\nU001 看到 S-01、S-02、S-03 ![截圖](<shot 1.png>)\n", encoding="utf-8")
        au = call("world.py", "audit", self.world_path, rep, "--strict")
        self.assertEqual(au.returncode, 0, au.stdout + au.stderr)


if __name__ == "__main__":
    unittest.main()
