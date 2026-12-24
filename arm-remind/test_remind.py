"""python3 -I test_remind.py"""
import datetime as dt, os, sys, tempfile, unittest, unittest.mock
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import remind as R

NOW = dt.datetime(2026, 11, 5, 10, 0)


class T(unittest.TestCase):
    def setUp(self): self.st = Path(tempfile.mkdtemp()) / "r.json"
    def add(self, *a, **k): return R.add(*a, store=self.st, now=NOW, thread=k.pop("thread", "t1"), **k)

    def test_when_forms(self):
        self.assertEqual(R.parse_when("+90m", NOW), NOW + dt.timedelta(minutes=90))
        self.assertEqual(R.parse_when("09:00", NOW), dt.datetime(2026, 11, 6, 9, 0))
        self.assertEqual(R.parse_when("2026-11-06 09:30", NOW), dt.datetime(2026, 11, 6, 9, 30))
        with self.assertRaises(SystemExit): R.parse_when("someday", NOW)

    def test_cron_next(self):
        self.assertEqual(R.next_after("30 9 * * *", NOW), dt.datetime(2026, 11, 6, 9, 30))
        self.assertEqual(R.next_after("*/20 * * * *", NOW), dt.datetime(2026, 11, 5, 10, 20))
        self.assertEqual(R.next_after("0 8 * * 1", NOW), dt.datetime(2026, 11, 9, 8, 0))   # Monday
        self.assertEqual(R.next_after("0 8 * * 1-5", NOW), dt.datetime(2026, 11, 6, 8, 0))
        self.assertEqual(R.next_after("0 8 29 2 *", NOW), dt.datetime(2028, 2, 29, 8, 0))
        for bad in ("* * *", "61 * * * *", "a b c d e", "*/0 * * * *"):
            with self.assertRaises(SystemExit): R.next_after(bad, NOW)

    def test_too_often_refused(self):
        with self.assertRaises(SystemExit): self.add("every", "* * * * *", "x")
        with self.assertRaises(SystemExit): self.add("every", "*/5 * * * *", "x")
        self.add("every", "*/15 * * * *", "ok")

    def test_names(self):
        self.add("at", "+1h", "@a1b2c look", to="a1b2c"); self.add("at", "+1h", "hi")
        for to, text in (("rootwarden", "x"), ("warden", "x"), ("person", "go @rootwarden"), ("person", "see @w1a2b"), ("person", "@warden do it"), ("new", "x"), ("person", "@new go"), ("claude", "x")):
            with self.assertRaises(SystemExit, msg=(to, text)): self.add("at", "+1h", text, to=to)

    def test_tick_posts_once_and_reschedules(self):
        got = []; self.add("at", "+10m", "one", to="a1b2c"); self.add("every", "0 12 * * *", "daily"); self.add("at", "+2h", "later")
        fired = R.tick(self.st, NOW + dt.timedelta(hours=3), lambda it, late: got.append((it["to"], it["text"], late)))
        self.assertEqual(len(fired), 3)
        left = R.load(self.st); self.assertEqual([i["cron"] for i in left], ["0 12 * * *"]); self.assertEqual(left[0]["due"], "2026-11-06T12:00")
        self.assertEqual(R.tick(self.st, NOW + dt.timedelta(hours=3), lambda *a: got.append(1)), [])

    def test_failed_post_is_kept(self):
        self.add("at", "+1m", "x")
        def boom(it, late): raise OSError
        self.assertEqual(R.tick(self.st, NOW + dt.timedelta(hours=1), boom), []); self.assertEqual(len(R.load(self.st)), 1)

    def test_post_command(self):
        seen = []
        it = {"to": "person", "text": "stand up", "thread": "t9"}
        R.post_as_remind(it, run=lambda cmd, **k: seen.append((cmd, k["input"])))
        self.assertEqual(seen[0][0][-4:], ["--as", "remind", "--thread", "t9"]); self.assertEqual(seen[0][1], "@person stand up")
        with self.assertRaises(SystemExit): R.post_as_remind({**it, "text": "@rootwarden hi"}, run=lambda *a, **k: None)

    def test_needs_a_thread_and_a_cap(self):
        with unittest.mock.patch.dict(os.environ):
            for k in ("HIVE_THREAD", "H2_THREAD"): os.environ.pop(k, None)
            with self.assertRaises(SystemExit): R.add("at", "+1h", "x", store=self.st, now=NOW, thread=None)
        for _ in range(R.MAX_ITEMS): self.add("at", "+1h", "x")
        with self.assertRaises(SystemExit): self.add("at", "+1h", "x")


class Defer(unittest.TestCase):
    """With a core that has its own remind, the module hands its reminders over and runs the core's."""
    def test_hands_over_and_execs_core(self):
        import os, json
        home = Path(tempfile.mkdtemp()); (home / "core").mkdir(); st = home / "st"
        (home / "core" / "remind.py").write_text("import fcntl, json\nfrom pathlib import Path\nSTATE = Path(%r)\n" % str(st) +
            "def load(p): return json.loads(Path(p).read_text()) if Path(p).exists() else []\n"
            "def save(i, p): Path(p).parent.mkdir(parents=True, exist_ok=True); Path(p).write_text(json.dumps(i))\n"
            "def lock(p): Path(p).parent.mkdir(parents=True, exist_ok=True); f = open(str(p) + '.lock', 'w'); fcntl.flock(f, fcntl.LOCK_EX); return f\n")
        mine = Path(tempfile.mkdtemp()) / "reminders.json"
        R.add("at", "+1h", "old one", store=mine, now=NOW, thread="t1")
        with unittest.mock.patch.object(R, "STATE", mine.parent), unittest.mock.patch("sys.stderr"):
            seen = []
            self.assertEqual(R.entry(["tick"], home=home, execv=lambda *a: seen.append(a)), 0); self.assertEqual(seen, [])
            R.entry(["list"], home=home, execv=lambda *a: seen.append(a))
        self.assertEqual([i["text"] for i in json.loads((st / "reminders.json").read_text())], ["old one"]); self.assertEqual(R.load(mine), [])
        self.assertEqual(seen[0][1][-2:], [str(home / "core" / "remind.py"), "list"])
        self.assertIsNone(R.core_remind(Path(tempfile.mkdtemp())))

    def test_box_goes_through_core_cli_and_keeps_its_store(self):
        """In a sandboxed agent (H2_BROKER set) the module runs `core/h2 remind`, which forwards to the broker, and hands nothing over from the box's own store."""
        import os
        home = Path(tempfile.mkdtemp()); (home / "core").mkdir(); (home / "core" / "remind.py").write_text("raise SystemExit('must not load')\n"); (home / "core" / "h2").write_text("")
        mine = Path(tempfile.mkdtemp()) / "reminders.json"
        R.add("at", "+1h", "boxed", store=mine, now=NOW, thread="t1")
        seen = []
        with unittest.mock.patch.object(R, "STATE", mine.parent), unittest.mock.patch.dict(os.environ, {"H2_BROKER": "/x/sock"}):
            R.entry(["at", "+1m", "hi"], home=home, execv=lambda *a: seen.append(a))
        self.assertEqual(seen[0][1][-5:], [str(home / "core" / "h2"), "remind", "at", "+1m", "hi"])
        self.assertEqual([i["text"] for i in R.load(mine)], ["boxed"])


if __name__ == "__main__": unittest.main()
