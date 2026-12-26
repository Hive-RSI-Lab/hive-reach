"""Signal, through signal-cli over JSON-RPC, in one of two ways. With "number" in the config the Hive has a Signal account of its own:
private messages to it count, and who may talk is settled by pairing, on Signal's fixed account id. Without it, it is a linked device on the
person's own account and only Note to Self is processed: every other envelope is dropped on sight, before its text or files are read, stored
or logged, and the code only ever messages the person."""
import base64, binascii, json, queue, re, shutil, subprocess, sys, threading, time, uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "conn"))
import conn as C

MAX_ATTACH = 50 * 2**20
SEEN_KEEP = 500
BIN = Path.home() / ".local/share/signal-cli/bin/signal-cli"  # where link.py puts it

NO_CLI = "signal-cli isn't installed: register.py and link.py in ~/modules/reach/conn-signal both fetch it"


def norm(n): return re.sub(r"[\s()-]", "", str(n or ""))


def self_note(env, me, me_uuid=""):
    """The sentMessage if this envelope is the person's own device writing to their own number, else None.
    Only the sender and destination are looked at here; nothing else of a message that fails is touched."""
    if not isinstance(env, dict) or not me: return None
    src = norm(env.get("sourceNumber") or env.get("source"))
    if src and src != norm(me) and src != me_uuid: return None
    sync = env.get("syncMessage")
    sm = sync.get("sentMessage") if isinstance(sync, dict) else None
    if not isinstance(sm, dict): return None
    dest = norm(sm.get("destinationNumber") or sm.get("destination"))
    ok = dest == norm(me) or (me_uuid and (sm.get("destinationUuid") == me_uuid or dest == me_uuid))
    return sm if ok and "groupInfo" not in sm else None


def private_message(env):
    """(sender's account id, dataMessage) if this envelope is a private message to the Hive's own account, else None. The id is Signal's
    fixed one: a number can change hands, and a profile name is whatever its owner types."""
    if not isinstance(env, dict): return None
    who, dm = env.get("sourceUuid"), env.get("dataMessage")
    if not who or not isinstance(dm, dict) or dm.get("groupInfo") or dm.get("groupV2"): return None
    if not dm.get("message") and not dm.get("attachments"): return None  # a reaction, a call, a timer change
    return str(who).lower(), dm


class Signal(C.Connector):
    name = "signal"; label = "Signal"; size = 4000
    self_chat_only = True; kind = "linked"

    def __init__(self, cfg=None, secret=""):
        super().__init__(cfg, secret)
        self.me = norm(self.cfg.get("self"))
        self.number = norm(self.cfg.get("number"))  # the Hive's own Signal number
        if self.number: self.self_chat_only, self.kind = False, "chat"
        self.account = self.number or self.me
        self.session = Path(self.cfg.get("session") or C.SECRETS / ("conn-signal-own" if self.number else "conn-signal-session"))
        self.proc, self.waiting, self.wlock = None, {}, threading.Lock()
        self.sent, self.inflight, self.q = {}, [], queue.Queue()  # timestamps of what we sent, texts being sent right now

    def argv(self):
        if self.cfg.get("cmd"): return list(self.cfg["cmd"])
        return [str(BIN)] if BIN.exists() else [shutil.which("signal-cli") or str(BIN)]

    def not_ours(self):
        """Why this isn't a login of the Hive's own, or "". Only such a login may write to other people: on the person's own account the
        pairing replies would reach their contacts, from them."""
        if self.number == self.me: return "\"number\" and \"self\" are the same: the Hive's own number has to be a spare one, not yours"
        linked = C.SECRETS / "conn-signal-session"
        if self.session.resolve() == linked.resolve(): return "that login is linked to your own account: the Hive's own number needs a login of its own"
        for f in (self.session / "data").glob("*"):  # signal-cli's account files; device 1 registered the number, any other is linked to someone's phone
            try: device = json.loads(f.read_text()).get("deviceId")
            except (OSError, ValueError, AttributeError): continue
            if isinstance(device, int) and device > 1: return "that login is a device linked to somebody's phone: the Hive's own number has to be registered with register.py"
        return ""

    def ready(self):
        if self.number:
            if self.not_ours(): return self.not_ours()
            if not self.has_cli(): return NO_CLI
            if not self.has_session(): return f"not registered yet: run `python3 -I ~/modules/reach/conn-signal/register.py {self.number}`"
            return self.open_session()
        if not self.me: return 'no number: put your own Signal number in ' + C.tilde(C.CONFIG / "signal.json") + ' as "self": "+46..."'
        if str(self.cfg["self"]) != self.me: return 'write "self" with no spaces or dashes, like "+46701234567"'
        if not self.has_cli(): return NO_CLI
        if not self.has_session():
            return f"not linked yet: run `python3 -I ~/modules/reach/conn-signal/link.py {self.me}` and scan the code"
        return self.open_session()

    def has_cli(self): return Path(self.argv()[0]).exists() or bool(shutil.which(self.argv()[0]))

    def has_session(self): return self.session.is_dir() and any(self.session.iterdir())

    def open_session(self):
        return f"the Signal login at {self.session} is readable by others: chmod 700 it" if self.session.stat().st_mode & 0o077 else ""

    def setup(self):
        if self.number:
            print("Message the Hive's number from your own Signal. It answers with a code: type `pair signal CODE` on the dashboard.")
            return {}
        print("Signal links as a second device on your own account. Run link.py, scan the code in Signal > Settings > Linked devices.")
        print("Only Note to Self is read; everything else the device could see is dropped. Read the README first.")
        return {"allow": [self.me], "home": self.me} if self.me else {}  # the person's own chat: no pairing

    # talking to signal-cli
    def call(self, method, params, timeout=60):
        proc = self.proc
        if not proc or proc.poll() is not None: raise RuntimeError("signal-cli isn't running")
        rid, ev, box = uuid.uuid4().hex, threading.Event(), {}
        self.waiting[rid] = (ev, box)
        try:
            with self.wlock:
                proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}) + "\n"); proc.stdin.flush()
            if not ev.wait(timeout): raise RuntimeError(f"signal-cli didn't answer {method}")
        finally: self.waiting.pop(rid, None)
        if "error" in box: raise RuntimeError(f"signal-cli refused {method}")  # its message may hold a number: not repeated
        return box.get("result") or {}

    def send(self, chat, text, files=()):
        if self.number: params = {"recipient": [str(chat)], "message": text or ""}
        else: params = {"noteToSelf": True, "message": text or ""}  # always the person's own number, whatever `chat` said
        if files: params["attachments"] = [str(Path(f).resolve()) for f in files]
        if text: self.inflight.append(text)
        try:
            ts = self.call("send", params).get("timestamp")
        finally:
            if text and text in self.inflight: self.inflight.remove(text)
        if ts:
            self.sent[ts] = 1
            for k in list(self.sent)[:-SEEN_KEEP]: del self.sent[k]

    def own_echo(self, sm, env):
        """What we sent comes back as a sync message from the person's own device. Dropped here, or the hive would answer itself."""
        ts = sm.get("timestamp") or env.get("timestamp")
        return ts in self.sent or (bool(sm.get("message")) and sm["message"] in self.inflight)

    def read(self, proc):
        for line in proc.stdout:
            try: obj = json.loads(line)
            except ValueError: continue
            if not isinstance(obj, dict): continue
            if "id" in obj and ("result" in obj or "error" in obj):
                w = self.waiting.get(obj["id"])
                if w: w[1].update(obj); w[0].set()
                continue
            env = (obj.get("params") or {}).get("envelope") if obj.get("method") == "receive" else None
            if self.number:
                got = private_message(env)
                if got: self.q.put(got)
                continue
            sm = self_note(env, self.me, self.cfg.get("self_uuid", ""))
            if sm is not None and not self.own_echo(sm, env): self.q.put((sm, env))
        self.q.put(None)

    def fetch(self, sm, sender):
        paths, failed = [], []
        for a in sm.get("attachments") or []:
            name = a.get("filename") or a.get("id") or "file"
            try:
                if (a.get("size") or 0) > MAX_ATTACH: raise RuntimeError("too big")
                data = base64.b64decode(self.call("getAttachment", {"id": a["id"], "recipient": sender}, 120)["data"], validate=False)
                if len(data) > MAX_ATTACH: raise RuntimeError("too big")
                p = C.inbox_dir(self.name) / (re.sub(r"[^\w.-]+", "_", name).lstrip(".") or "file")
                p.write_bytes(data); paths.append(p)
            except (RuntimeError, KeyError, TypeError, binascii.Error, OSError):
                failed.append(name)
        return paths, failed

    def deliver(self, sm, env, inbound):
        text = sm.get("message") or ""
        files, failed = self.fetch(sm, self.me)
        if failed: text += "\n(attached files that couldn't be fetched: " + ", ".join(failed) + ")"
        ts = sm.get("timestamp") or env.get("timestamp")
        inbound(C.Msg(chat=self.me, sender=self.me, text=text, id=str(ts), dm=True, name="you", files=files))

    def deliver_private(self, who, dm, inbound):
        text = dm.get("message") or ""
        files, failed = self.fetch(dm, who) if self.trusted(who) else ([], [])  # a stranger's files never reach the disk
        if failed: text += "\n(attached files that couldn't be fetched: " + ", ".join(failed) + ")"
        inbound(C.Msg(chat=who, sender=who, text=text, id=f"{who}:{dm.get('timestamp')}", dm=True, files=files))

    def listen(self, inbound):
        if self.number and self.not_ours(): raise PermissionError(self.not_ours())
        cmd = self.argv() + ["--config", str(self.session), "-a", self.account, "jsonRpc", "--ignore-attachments"]  # attachments only on request, below
        proc = self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
        threading.Thread(target=self.read, args=(proc,), daemon=True).start()
        try:
            while True:
                try: item = self.q.get(timeout=1)
                except queue.Empty:
                    if proc.poll() is not None: raise RuntimeError("signal-cli stopped")
                    continue
                if item is None: raise RuntimeError("signal-cli stopped")
                (self.deliver_private if self.number else self.deliver)(*item, inbound)
        finally:
            proc.kill(); self.proc = None


CONNECTOR = Signal
