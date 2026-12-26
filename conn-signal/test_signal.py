"""Against a fake signal-cli script (no Java, no network): python3 -I test_signal.py"""
import json, os, stat, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "conn")); sys.path.insert(0, str(Path(__file__).resolve().parent))
import conn as C
import connector as S
import link, register

ME = "+10000000001"
FAKE = Path(__file__).resolve().parent / "fake_signal_cli.py"


def make(tmp):
    session = Path(tmp) / "session"; session.mkdir(mode=0o700); (session / "data").write_text("x"); session.chmod(0o700)
    os.environ["FAKE_LOG"] = str(Path(tmp) / "calls.log")
    return S.Signal({"self": ME, "session": str(session), "cmd": [sys.executable, "-I", str(FAKE)]})


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(); C.DATA = Path(self.tmp) / "data"
        self.c = make(self.tmp); self.got = []; self.done = threading.Event()
        def inbound(m):
            self.got.append(m)
            if m.text.startswith("echo-check"): self.done.set()
        self.t = threading.Thread(target=self.run_listen, args=(inbound,), daemon=True); self.t.start()
        for _ in range(100):
            if self.c.proc and self.got: break
            time.sleep(0.05)

    def run_listen(self, inbound):
        try: self.c.listen(inbound)
        except RuntimeError: pass  # killed at teardown

    def tearDown(self):
        if self.c.proc: self.c.proc.kill()

    def calls(self): return (Path(self.tmp) / "calls.log").read_text() if (Path(self.tmp) / "calls.log").exists() else ""

    def test_only_note_to_self_gets_through(self):
        time.sleep(0.3)
        self.assertEqual([m.text for m in self.got], ["note to self"])
        m = self.got[0]
        self.assertEqual((m.chat, m.sender, m.dm), (ME, ME, True))
        self.assertEqual(m.files[0].read_bytes(), b"hello"); self.assertNotIn("..", m.files[0].name)

    def test_nothing_of_other_chats_is_fetched_or_kept(self):
        time.sleep(0.3)
        self.assertNotIn("otherfile", self.calls())
        self.assertEqual(self.calls().count("getAttachment"), 1)
        self.assertNotIn("SECRET", repr(self.got))

    def test_own_echo_is_dropped(self):
        for text in ("hello from the hive", "race"):
            self.c.send(ME, text)
        time.sleep(0.5)
        self.assertEqual([m.text for m in self.got], ["note to self"])  # neither send came back as a message
        self.assertEqual(self.calls().count('"send"'), 2)
        self.assertTrue(json.loads(self.calls().splitlines()[-1])[1]["noteToSelf"])

    def test_a_new_message_after_an_echo_still_arrives(self):
        self.c.send(ME, "x")
        self.c.q.put(({"timestamp": 5000, "message": "from the person"}, {}))
        time.sleep(1.2)
        self.assertEqual([m.text for m in self.got][-1], "from the person")

    def test_send_to_anyone_else_is_refused_in_code(self):
        with self.assertRaises(PermissionError): self.c.send("+10000000002", "hi")
        self.assertNotIn('"send"', self.calls())

    def test_filter_pure(self):
        env = lambda **sm: {"sourceNumber": ME, "syncMessage": {"sentMessage": sm}}
        self.assertIsNotNone(S.self_note(env(destinationNumber="+1 000 000 0001"), ME))
        self.assertIsNone(S.self_note(env(destinationNumber="+10000000002"), ME))
        self.assertIsNone(S.self_note(env(), ME))
        self.assertIsNone(S.self_note({"sourceNumber": "+10000000002", "syncMessage": {"sentMessage": {"destinationNumber": ME}}}, ME))
        self.assertIsNone(S.self_note({"dataMessage": {"message": "x"}}, ME))
        self.assertIsNone(S.self_note(env(destinationNumber=ME), ""))

    def test_setup_trusts_the_person_and_ready_checks_session(self):
        self.assertEqual(self.c.setup(), {"allow": [ME], "home": ME})
        self.assertEqual(self.c.ready(), "")
        self.c.session.chmod(0o755); self.assertIn("chmod 700", self.c.ready()); self.c.session.chmod(0o700)
        self.assertIn("number", S.Signal({}).ready())
        self.assertIn("not linked", S.Signal({"self": ME, "session": self.tmp + "/none", "cmd": [sys.executable]}).ready())

    def test_class_flags(self):
        self.assertTrue(S.Signal.self_chat_only); self.assertEqual(S.Signal.kind, "linked")
        self.assertEqual(json.loads((Path(__file__).parent / "module.json").read_text())["kind"], "linked")

    def test_link_picks_the_plain_release(self):
        rel = {"tag_name": "v0.13.9", "assets": [{"name": "signal-cli-0.13.9.tar.gz.asc"}, {"name": "signal-cli-0.13.9-Linux-native.tar.gz"}, {"name": "signal-cli-0.13.9.tar.gz"}]}
        self.assertEqual(link.pick_asset(rel)["name"], "signal-cli-0.13.9.tar.gz")

    def test_link_code_goes_in_on_stdin_and_falls_back(self):
        ran = []
        def fake_run(cmd, input=None, text=None):
            ran.append((cmd, input)); return type("R", (), {"returncode": 0 if cmd[0] == "uv" else 1})
        with mock.patch.object(link.shutil, "which", lambda t: t), mock.patch.object(link.subprocess, "run", fake_run):
            self.assertTrue(link.draw("sgnl://secret"))
        self.assertEqual([c[0] for c, _ in ran], ["qrencode", "uv"])
        for cmd, given in ran: self.assertNotIn("secret", " ".join(cmd)); self.assertEqual(given, "sgnl://secret")
        with mock.patch.object(link.shutil, "which", lambda t: None): self.assertFalse(link.draw("sgnl://secret"))


class Own(unittest.TestCase):
    """The Hive's own number."""
    NUM = "+10000000009"

    def setUp(self):
        self.tmp = tempfile.mkdtemp(); C.DATA = Path(self.tmp) / "data"
        p = mock.patch.dict(os.environ, FAKE_OWN="1", FAKE_LOG=str(Path(self.tmp) / "calls.log")); p.start(); self.addCleanup(p.stop)
        self.session = Path(self.tmp) / "own"; self.session.mkdir(mode=0o700); (self.session / "data").write_text("x")
        self.cfg = {"number": self.NUM, "session": str(self.session), "cmd": [sys.executable, "-I", str(FAKE)], "allow": ["aaaa-friend"]}
        self.c = S.Signal(self.cfg)

    def listen(self, inbound):
        def go():
            try: self.c.listen(inbound)
            except RuntimeError: pass
        threading.Thread(target=go, daemon=True).start()
        self.addCleanup(lambda: self.c.proc and self.c.proc.kill())

    def wait(self, ok):
        for _ in range(100):
            if ok(): return
            time.sleep(0.05)
        self.fail("nothing came")

    def calls(self):
        f = Path(self.tmp) / "calls.log"
        return [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []

    def test_private_messages_only_and_no_stranger_files(self):
        got = []; self.listen(got.append); self.wait(lambda: len(got) >= 2); time.sleep(0.3)
        self.assertEqual([(m.sender, m.text, m.dm) for m in got], [("aaaa-friend", "hello hive", True), ("bbbb-stranger", "let me in", True)])
        self.assertEqual(got[0].files[0].read_bytes(), b"hello"); self.assertEqual(got[1].files, [])
        self.assertEqual([c for c in self.calls() if c[0] == "getAttachment"], [["getAttachment", {"id": "a1", "recipient": "aaaa-friend"}]])

    def test_a_reply_goes_to_that_chat(self):
        self.listen(lambda m: None); self.wait(lambda: self.c.proc)
        self.c.send("aaaa-friend", "hi")
        self.assertEqual([c for c in self.calls() if c[0] == "send"], [["send", {"recipient": ["aaaa-friend"], "message": "hi"}]])  # the friend's file may be asked for after it

    def test_with_the_bridge_a_stranger_gets_a_code_and_the_friend_reaches_the_board(self):
        board = Path(self.tmp) / "board.jsonl"; board.write_text(""); posts, sent = [], []
        def post(text, thread, files=(), routed=False): posts.append(text); return "p1"
        b = C.Bridge("signal", lambda *a: sent.append(a), self.cfg, board=board, state=Path(self.tmp) / "st", post=post, agent_fn=lambda t: None)
        self.listen(b.inbound); self.wait(lambda: posts and b.db.execute("select 1 from pending").fetchone())
        for _ in range(3): b.pump()
        self.assertTrue(any("hello hive" in p for p in posts)); self.assertFalse(any("let me in" in p for p in posts))
        self.assertEqual({a[0] for a in sent if "pair signal" in a[1]}, {"bbbb-stranger"})

    def test_ready_and_the_two_ways_stay_apart(self):
        self.assertEqual(self.c.ready(), ""); self.assertEqual(self.c.setup(), {})
        self.assertIn("register.py", S.Signal(self.cfg | {"session": self.tmp + "/none"}).ready())
        self.session.chmod(0o755); self.assertIn("chmod 700", self.c.ready())
        self.assertNotEqual(S.Signal({"number": self.NUM}).session, S.Signal({"self": ME}).session)
        self.assertTrue(S.Signal({"self": ME}).self_chat_only); self.assertFalse(self.c.self_chat_only)

    def test_never_on_the_persons_own_account(self):
        """Their number, the linked login (also through a link), or a copy of one: not ready, and nothing is started or sent."""
        sec = Path(self.tmp) / "sec"; linked = sec / "conn-signal-session"; (linked / "data").mkdir(parents=True); linked.chmod(0o700)
        alias = Path(self.tmp) / "alias"; alias.symlink_to(linked)
        copy = Path(self.tmp) / "copy"; (copy / "data").mkdir(parents=True, mode=0o700); copy.chmod(0o700)
        (copy / "data/accounts.json").write_text('{"accounts": [{"path": "123"}]}'); (copy / "data/123").write_text('{"deviceId": 3}')
        with mock.patch.object(C, "SECRETS", sec):
            for change in ({"self": self.NUM}, {"session": str(linked)}, {"session": str(alias)}, {"session": str(copy)}):
                c = S.Signal(self.cfg | change); got = []
                self.assertRegex(c.ready(), "spare|linked", change)
                self.assertRaises(PermissionError, c.listen, got.append)
                self.assertIsNone(c.proc); self.assertRaises(RuntimeError, c.send, "bbbb-stranger", "x"); self.assertEqual(got, [])
            self.assertEqual(self.calls(), [])
            (copy / "data/123").write_text('{"deviceId": 1}'); self.assertEqual(S.Signal(self.cfg | {"session": str(copy)}).ready(), "")

    def test_a_changed_number_or_login_raises_the_alert(self):
        cfg = dict(self.cfg); b = C.Bridge("signal", lambda *a: None, cfg, board=Path(self.tmp) / "b", state=Path(self.tmp) / "st", post=lambda *a, **k: "p", cfg_fn=lambda: cfg)
        b.known(); self.assertEqual(b.allow_diff(), ([], []))
        for k in ("number", "session"):
            old = cfg[k]; cfg[k] = "+10000000008" if k == "number" else "/elsewhere"; b.checked = 0; b.check_allow(); cfg[k] = old
            said = [r["text"] for r in b.db.execute("select text from audit")]
            self.assertIn("@person", said[-1]); self.assertIn(k, said[-1]); self.assertNotIn("+1000", "".join(said))

    def test_register(self):
        """Captcha first, then the code, then a name; nothing is saved when Signal says no."""
        for good in (True, False):
            ran, saved = [], []
            def cli(number, *a):
                ran.append(a)
                if a == ("register",): return 1, "Captcha invalid or required for verification"
                if a[0] == "verify" and not good: return 1, "Invalid code"
                return 0, ""
            answers = iter(["yes", "signalcaptcha://tok", "123-456"])
            with mock.patch.object(register, "cli", cli), mock.patch.object(register, "ask", lambda q: next(answers)), \
                 mock.patch.object(register.link, "SHARE", Path(self.tmp)), mock.patch.object(register.link, "fetch_release", lambda: None), \
                 mock.patch.object(C, "SECRETS", Path(self.tmp) / "sec"), mock.patch.object(C, "save_allow", lambda n, c: saved.append(c)), \
                 mock.patch.object(C, "load_config", lambda n: {}), mock.patch.object(C, "env", lambda n: None), mock.patch("builtins.print"):
                if good: register.main([self.NUM])
                else: self.assertRaises(SystemExit, register.main, [self.NUM])
            self.assertEqual(ran[1:3], [("register", "--captcha", "signalcaptcha://tok"), ("verify", "123456")])
            self.assertEqual(saved, [{"number": self.NUM}] if good else [])
        with mock.patch.object(C, "env", lambda n: "someagent"): self.assertRaises(SystemExit, register.main, [self.NUM])


if __name__ == "__main__":
    unittest.main()
