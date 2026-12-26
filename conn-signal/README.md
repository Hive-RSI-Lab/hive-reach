# conn-signal

Talk to the hive from Signal, through signal-cli (an unofficial client). Two ways; use one:

- **The Hive's own number** (`"number"` in the config): a spare number the Hive registers for itself. You message it like any contact, and it never sees your other chats.
- **Your own account** (`"self"`): a linked device that reads only your Note to Self.

## The Hive's own number

1. Get a number that can take a text or a call and that nobody uses Signal on: registering it signs them out.
2. In a shell of your own, not an agent's: `python3 -I ~/modules/reach/conn-signal/register.py +46701234567` (`--voice` to get the code by phone call). It fetches signal-cli if needed, asks for Signal's captcha and the code, and names the account "Hive".
3. `conn on signal --days 7` for a trial: a timer switches it off after a week, also if the machine was off at that moment.
4. Message the number from your own Signal. It answers with a code; type `pair signal CODE` on the dashboard. Until then nothing you send reaches the hive.

Who may talk goes by Signal's fixed account id, not the number or name. Groups, reactions, edits and calls are ignored, and a stranger's files are never asked for. If you reinstall Signal your safety number changes, and signal-cli may refuse to talk until the new one is trusted (`signal-cli trust`). Keep the number: whoever gets it next could register it on Signal and take the account.

It refuses to run this way on your own account: when `number` equals `self`, or when the login is a linked device. An agent can't change `number` or `session` with `conn set`, and an edit to the file raises an alert.

The login lives in `~/.config/hive/secrets/conn-signal-own/` (mode 700). Any agent here could use it to write as the Hive; none of your own chats are in it.

Not yet tried with a real registered number. Signal's captcha may insist on being solved from the same internet address as the machine that registers.

**Files don't arrive yet, in either way of using this.** signal-cli runs with `--ignore-attachments`, so nobody's files reach the disk, and its `getAttachment` only reads files it already downloaded. The message comes through with a note that the file couldn't be fetched. Very long messages may arrive cut short, since Signal sends their full text as a file. The tests don't show this: the fake script always hands the file over. (Read in signal-cli 0.14.11's source, not tried on a live account.)

After registering, a registration lock PIN (`signal-cli --config ~/.config/hive/secrets/conn-signal-own -a +NUMBER setPin PIN`) makes it harder for someone else to register the number.

# Your own account (Note to Self)

## Read this before you scan anything

A linked device can see all of your chats, not just one. **Only the self-chat is processed**: everything else is dropped the moment it arrives, before its text or files are stored, logged or read, and attachments from other chats are never fetched. **The code will only ever message you**: sending to any other chat is refused in code. The link session is a credential (it is as good as a logged-in device), kept in a folder only you can read and never logged. Messages the connector sends to the chat come back as echoes; they are recognised and ignored so the hive does not talk to itself.

**Any agent here could read these chats.** The link session sits under the same account as every agent, and `self` is a plain config field. So any agent could in principle read your chats or message someone else in your name. The self-chat rule above only holds for code that goes through this connector. **For the test we recommend a spare number**, so that what's exposed isn't your real chats. It's your choice.

Signal tolerates linked devices officially, but signal-cli is an unofficial client; a dedicated spare number is the cautious choice.

## Set up (your steps)

1. Put your own number in `~/.config/hive/conn/signal.json`: `{"self": "+46701234567"}` (no spaces).
2. Run `python3 -I ~/modules/reach/conn-signal/link.py +46701234567`. The first time, it downloads the official signal-cli release (AsamK/signal-cli on GitHub, Java build, checked against GitHub's sha256) into `~/.local/share/`. Java must be installed (it is on the tower).
3. In Signal on your phone: Settings, Linked devices, Link new device, scan the QR code it shows (drawn by `qrencode`, or by `segno` through `uv`; with neither you get the `sgnl://` text).
4. `conn on signal`. You are trusted from the start: your own chat needs no pairing.

The session lives in `~/.config/hive/secrets/conn-signal-session/` (mode 700).

## What it can't do

Groups and other people's chats (dropped on purpose). Files, for now (see above). Tried with the real signal-cli 0.14.11 (2026-12-25): it installs, and Signal hands out a link code. Not yet tried: a finished link, or a message through it. The tests use a fake script that speaks the same JSON-RPC.
