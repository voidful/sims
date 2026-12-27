"""需要 node 和 Chrome；沒有就跳過。python3 -m unittest discover -s tests -k Browse"""
import http.server
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE = ROOT / "examples/camping-site/index.html"
FIXED = ROOT / "evals/retest-after-revision/files/index.html"
PAGE = """<meta charset=utf-8><body style="margin:0"><form method=post action=/order><button style="width:300px;height:80px">買</button></form>
<button style="width:300px;height:80px;display:block" onclick="document.title=confirm('確定刪除？')?'刪了':'留著'">刪除</button>
<a href="/other" target=_blank style="display:block;height:80px">說明</a>
<form method=post action=/order target=_blank><button style="width:300px;height:80px">在新分頁買</button></form>"""


def cli(*args):
    return subprocess.run(["node", ROOT / "scripts/browse.js", *map(str, args)], capture_output=True, text=True, timeout=90)


@unittest.skipUnless(shutil.which("node"), "沒有 node")
class Browse(unittest.TestCase):
    count = 0

    def setUp(self):
        Browse.count += 1
        self.id = f"t{os.getpid()}-{Browse.count}"
        self.dir = tempfile.mkdtemp()
        self.addCleanup(cli, "close", self.id)

    def open(self, url, *options):
        r = cli("open", self.id, url, "--shots", self.dir, *options)
        if "找不到 Chrome" in r.stderr:
            self.skipTest("沒有 Chrome")
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def do(self, *args):
        r = cli(self.id, *args)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def serve(self):
        posts = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def reply(self, body):
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(body.encode())

            def do_GET(self):
                if self.path == "/login":
                    return self.reply("<script>document.cookie='sid=42';localStorage.token='abc'</script>in")
                if self.path == "/me":
                    return self.reply(f"<h1>{self.headers.get('Cookie')} <script>document.write(localStorage.token)</script></h1>")
                if self.path == "/pick":
                    return self.reply("""<meta charset=utf-8><body style="margin:0"><select aria-label=縣市 style="width:300px;height:80px" onchange="document.title=this.value;out.innerText='看'+this.value">
                        <option value="">全臺灣<option value=TPE>臺北市<option value=TXG>臺中市</select><p id=out></p>""")
                self.reply(PAGE if self.path == "/" else "<meta charset=utf-8><h1>說明頁</h1>")

            def do_POST(self):
                posts.append(self.path)
                self.reply("<meta charset=utf-8><h1>買到了</h1>")

            def log_message(self, *a):
                pass
        server = http.server.ThreadingHTTPServer(("0.0.0.0", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_port, posts

    def test_reader_gets_names_but_no_screenshot_and_no_pointer(self):
        out = self.open(SITE, "--only", "reader")
        self.assertNotIn("截圖", out)
        self.assertIn("button 「訂位」", out)
        self.assertFalse(list(pathlib.Path(self.dir).glob("*.png")))
        self.assertIn("不能用 tap", cli(self.id, "tap", 1, 1).stderr)

    def test_keyboard_reports_where_focus_lands(self):
        self.open(SITE, "--only", "keyboard")
        self.assertIn("搜尋", self.do("key", "Tab"))
        self.assertIn("不能用 scroll", cli(self.id, "scroll", 100).stderr)

    def test_enter_while_composing_exposes_the_ime_bug(self):
        self.open(SITE, "--only", "reader")
        self.assertIn("No results.", self.do("key", "Tab", "ime", "ㄏㄨˊ", "湖"))
        cli("close", self.id)
        self.open(FIXED, "--only", "reader")
        out = self.do("key", "Tab", "ime", "ㄏㄨˊ", "湖")
        self.assertNotIn("No results.", out)
        self.assertIn("內容=「湖」", out)

    def test_public_sites_never_receive_a_submit_unless_allowed(self):
        port, posts = self.serve()
        self.assertIn("正式網站", self.open(f"http://0.0.0.0:{port}/"))
        self.assertIn("擋下送出：POST", self.do("tap", 50, 40))
        cli("close", self.id)
        self.open(f"http://0.0.0.0:{port}/")
        self.assertIn("擋下送出：POST", self.do("tap", 50, 290, "wait", 800))
        self.assertEqual(posts, [])
        cli("close", self.id)
        self.open(f"http://0.0.0.0:{port}/", "--allow-submit", "staging.example.com")
        self.assertIn("擋下送出：POST", self.do("tap", 50, 40))
        self.assertEqual(posts, [])
        cli("close", self.id)
        self.open(f"http://0.0.0.0:{port}/", "--allow-submit", "staging.example.com, 0.0.0.0")
        self.do("tap", 50, 40)
        self.assertEqual(posts, ["/order"])

    def test_local_sites_can_submit(self):
        port, posts = self.serve()
        self.open(f"localhost:{port}/", "--device", "phone")
        self.do("tap", 50, 40)
        self.assertEqual(posts, ["/order"])

    def test_dialogs_wait_for_an_answer_and_new_tabs_are_followed(self):
        port, _ = self.serve()
        self.open(f"localhost:{port}/", "--only", "reader")
        self.assertIn("確定刪除？", self.do("key", "Tab", "key", "Tab", "key", "Enter"))
        self.assertIn("留著", self.do("dismiss"))
        out = self.do("key", "Tab", "key", "Enter", "wait", "500")
        self.assertIn("開了新分頁", out)
        self.assertIn("說明頁", self.do("look"))
        self.assertIn("刪除", self.do("closetab"))

    def test_sign_in_can_be_reused_without_being_printed(self):
        port, _ = self.serve()
        self.open(f"localhost:{port}/login")
        first, self.id = self.id, self.id + "b"
        self.addCleanup(cli, "close", self.id)
        out = self.open(f"localhost:{port}/me", "--only", "reader", "--login-from", first)
        self.assertRegex(out, "sid=42 *abc")
        self.assertNotIn("abc", cli(first, "__login").stdout)

    def test_patience_runs_out(self):
        self.open(SITE, "--patience", "2")
        self.assertIn("耐心用完", self.do("key", "Tab", "key", "Tab", "key", "Tab"))

    def test_typing_puts_exactly_those_characters_in_the_field(self):
        self.open("data:text/html,<input autofocus><script>onkeydown=e=>document.title=e.key</script>", "--only", "reader")
        text = "a.b(c)d%e&f'g#h$i!j-k_l@m+N O=2;~`[]{}/?\\|<>*^,:"
        self.assertIn(f"內容=「{text}」", self.do("type", text))
        self.assertIn(f"內容=「{text[:-1]}」", self.do("key", "Backspace"))

    def test_tap_by_name_reports_what_covers_it(self):
        self.open(SITE, "--size", "390x844", "--touch")
        self.do("tapon", "訂位")
        self.do("scroll", 900)
        self.assertRegex(self.do("tapon", "確認訂位"), "被「我們使用 Cookie.*蓋住")
        self.assertIn("找不到「沒這個」", cli(self.id, "tapon", "沒這個").stderr)

    def test_two_quick_taps_keep_the_gap(self):
        self.open("data:text/html,<body style='height:90vh' onclick=\"if(window.t)alert('gap '+Math.round(performance.now()-t));t=performance.now()\">")
        gap = int(re.search(r"gap (\d+)", self.do("taptwice", 50, 50, 100)).group(1))
        self.assertTrue(90 <= gap <= 200, gap)

    def test_dropdowns_list_their_options_and_can_be_picked(self):
        port, _ = self.serve()
        self.open(f"http://localhost:{port}/pick", "--only", "reader")
        self.assertIn("●全臺灣｜臺北市｜臺中市", self.do("key", "Tab"))
        out = self.do("pick", "臺中")
        self.assertIn("選了「臺中市」", out)
        self.assertIn("看TXG", out)
        self.assertIn("沒有「臺東」", self.do("pick", "臺東"))
        cli("close", self.id)
        self.open(f"http://localhost:{port}/pick")
        self.assertIn("●全臺灣｜臺北市｜臺中市", self.do("tap", "100", "40"))

    def test_hidden_parts_are_gone_from_every_page(self):
        port, _ = self.serve()
        out = self.open(f"http://localhost:{port}/", "--only", "reader", "--hide", "a, h1")
        self.assertIn("刪除", out)
        self.assertNotIn("link 「說明」", out)
        self.assertNotIn("說明頁", self.do("key", "Tab", "key", "Enter"))

    def test_zoom_keeps_the_picture_size_and_the_tap_position(self):
        self.open(SITE, "--size", "640x1136", "--zoom", "2")
        png = sorted(pathlib.Path(self.dir).glob("*.png"))[-1].read_bytes()
        self.assertEqual((int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")), (640, 1136))

    def test_closing_removes_its_own_temp_profile(self):
        home = pathlib.Path(tempfile.gettempdir()) / "sims-browse"
        self.open(SITE)
        self.assertIn("已關閉", cli("close", self.id).stdout)
        self.assertFalse((home / f"{self.id}.sock").exists())
        self.assertIn("沒有開著", cli(self.id, "look").stderr)

    @unittest.skipIf(os.name == "nt", "用 shell 檔假裝瀏覽器")
    def test_a_browser_that_dies_leaves_nothing_behind(self):
        fake = pathlib.Path(self.dir) / "chrome"
        fake.write_text("#!/bin/sh\nexit 3\n")
        fake.chmod(0o755)
        r = subprocess.run(["node", ROOT / "scripts/browse.js", "open", self.id, "about:blank", "--shots", self.dir],
                           capture_output=True, text=True, timeout=60, env={**os.environ, "CHROME": str(fake), "TMPDIR": self.dir})
        self.assertIn("瀏覽器沒有啟動", r.stderr)
        home = pathlib.Path(self.dir) / "sims-browse"
        self.assertIn("代碼 3", (home / f"{self.id}.log").read_text(encoding="utf-8"))
        time.sleep(1)
        self.assertEqual(list(home.glob("profile-*")), [])

    @unittest.skipIf(os.name == "nt", "Windows uses named pipes")
    def test_long_temp_paths_keep_two_users_separate(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            folder = root / ("長" * 40)
            folder.mkdir()
            first, second = self.id + "a", self.id + "b"

            def run(*args):
                return subprocess.run(["node", ROOT / "scripts/browse.js", *args], cwd=root,
                                      capture_output=True, text=True, timeout=45,
                                      env={**os.environ, "TMPDIR": str(folder)})

            try:
                for user, title in [(first, "ALPHA"), (second, "BETA")]:
                    result = run("open", user, "data:text/html,<h1>" + title + "</h1>",
                                 "--only", "reader", "--shots", user)
                    if "找不到 Chrome" in result.stderr:
                        self.skipTest("沒有 Chrome")
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn(title, result.stdout)
                    self.assertTrue((root / user / "actions.log").exists())
                self.assertIn("ALPHA", run(first, "look").stdout)
                self.assertIn("已關閉", run("close", first).stdout)
                self.assertIn("BETA", run(second, "look").stdout)
            finally:
                for user in (first, second):
                    run("close", user)
            self.assertEqual(list((folder / "sims-browse").glob("*.sock")), [])

    def test_wrong_options_are_explained(self):
        for args, expect in [(["x", "--device", "watch"], "phone-small"), (["x", "--fast"], "--fast"), (["x", "--allow-submit", "https://a.b/c"], "只寫網域"), ([], "網址")]:
            self.assertRegex(cli("open", self.id, *args).stderr, re.escape(expect))
        self.assertIn("不認識", cli("status", "--unknown").stderr)
        self.assertIn("只能用", cli("status", "../evil").stderr)

    def test_structured_events_jsonl_and_status_command(self):
        import json
        port, _ = self.serve()
        self.open(f"http://0.0.0.0:{port}/", "--round", "2", "--channel", "staging-web", "--patience", "2")
        # status checks live session without incrementing steps or writing extra screenshots
        before_pngs = len(list(pathlib.Path(self.dir).glob("*.png")))
        st_all = cli("status")
        self.assertEqual(st_all.returncode, 0, st_all.stderr)
        self.assertIn(self.id, st_all.stdout)
        self.assertIn("staging-web", st_all.stdout)
        st_one = cli("status", self.id, "--json")
        self.assertEqual(st_one.returncode, 0, st_one.stderr)
        info = json.loads(st_one.stdout)
        self.assertEqual(info["id"], self.id)
        self.assertEqual(info["round"], 2)
        self.assertEqual(info["channel"], "staging-web")
        self.assertEqual(info["steps"], 1)  # open performs the initial look (step 1)
        st_again = json.loads(cli("status", self.id, "--json").stdout)
        self.assertEqual(st_again["steps"], info["steps"])
        self.assertEqual(len(list(pathlib.Path(self.dir).glob("*.png"))), before_pngs)

        # Trigger blocked submit and patience exhaustion
        self.do("tap", 50, 40)
        self.do("key", "Tab", "key", "Tab")
        self.assertIn("已關閉", cli("close", self.id).stdout)

        events_path = pathlib.Path(self.dir) / "events.jsonl"
        self.assertTrue(events_path.exists())
        rows = [json.loads(line) for line in events_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        types = [r["event_type"] for r in rows]
        self.assertEqual(types[0], "session_start")
        self.assertEqual(types[-1], "session_end")
        self.assertTrue(all(r["round"] == 2 and r["channel"] == "staging-web" and r["person"] == self.id for r in rows))
        actions = [r for r in rows if r["event_type"] == "action"]
        self.assertTrue(any(r.get("blocked_submits") for r in actions))
        self.assertTrue(any(r.get("patience_exhausted") for r in actions))
        self.assertFalse(rows[-1]["crashed"])


if __name__ == "__main__":
    unittest.main()
