"""Gives the Hive a Signal number of its own. Run by the person: python3 -I register.py +46701234567 [--voice]
The number must be a spare one: registering it signs out whoever uses Signal on it. Asks for Signal's captcha and the code Signal sends,
and keeps the login in ~/.config/hive/secrets/conn-signal-own (mode 700)."""
import re, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "conn")); sys.path.insert(0, str(Path(__file__).resolve().parent))
import conn as C
import link

CAPTCHA = "https://signalcaptchas.org/registration/generate.html"


def ask(question): return input(question).strip()


def session(): return C.SECRETS / "conn-signal-own"


def cli(number, *args):
    """(exit code, everything it said)"""
    r = subprocess.run([str(link.SHARE / "signal-cli/bin/signal-cli"), "--config", str(session()), "-a", number, *args], capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


def request_code(number, voice):
    args = ["register"] + (["--voice"] if voice else [])
    rc, said = cli(number, *args)
    if rc and "captcha" in said.lower():
        print(f"\nSignal wants to know you're a person. Open this in a browser and solve it:\n\n  {CAPTCHA}\n")
        print('Then right-click "Open Signal", copy the link, and paste it here within a minute.')
        rc, said = cli(number, *args, "--captcha", ask("Link: ").strip("'\""))
    if rc: sys.exit(f"Signal didn't send a code: {said}\nTry again in a while; too many tries in a row get refused for some hours.")


def main(argv):
    if C.env("NAME"): sys.exit("only the person can do this, in a shell of their own")
    voice = "--voice" in argv
    numbers = [a for a in argv if a != "--voice"]
    if len(numbers) != 1 or not re.fullmatch(r"\+[1-9]\d{6,14}", numbers[0]):
        sys.exit("usage: register.py +number [--voice]   (the Hive's spare number, with country code and no spaces; --voice: Signal calls it instead of texting)")
    number = numbers[0]
    if ask(f"{number} becomes the Hive's. If anyone uses Signal on it now, they get signed out. Go on? (yes/no) ").lower() not in ("y", "yes"): sys.exit("Nothing done.")
    if not (link.SHARE / "signal-cli/bin/signal-cli").exists(): link.fetch_release()
    session().mkdir(parents=True, exist_ok=True, mode=0o700); session().chmod(0o700)
    request_code(number, voice)
    rc, said = cli(number, "verify", re.sub(r"\D", "", ask("Code Signal sent: ")))
    if rc: sys.exit(f"That didn't work: {said}\nRun this again for a new code.")
    C.save_allow("signal", C.load_config("signal") | {"number": number})
    rc, said = cli(number, "updateProfile", "--name", "Hive")
    if rc: print(f"(Registered, but the name didn't take: {said})")
    print("Registered. Now: conn on signal")


if __name__ == "__main__":
    main(sys.argv[1:])
