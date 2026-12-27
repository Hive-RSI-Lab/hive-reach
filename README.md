# hive-reach

Ways between a [Hive](https://github.com/ihsan-sa/hive) and the world, in one module. A Hive is a team of AI agents that runs on your own computer, and the software is open source. Every part is off until you set it up, and each one guards what it touches.

- `conn/` the shared base for connectors (private chats only, pairing codes, one chat per board thread, rate cap) and the `conn` command. See `conn/README.md`, `conn/BUILDING.md` (add a connector) and `conn/RESEARCH.md`.
- `conn-*/` 20 connectors: Telegram, Discord, Matrix, Signal, WhatsApp, iMessage, SMS, email, Teams, Google Chat, Mattermost, Rocket.Chat, Zulip, XMPP, IRC, Nextcloud, ntfy, Gotify, web push, webhooks.
- `arm-*/` guarded arms out: `browser` (throwaway Chrome profile; needs the dash module's `chrome_pipe.mjs` or `BROWSER_PIPE`), `cal` (read-only), `ha` (Home Assistant), `hook`, `remind`, `watch`.

Install: `hive module add reach`. It posts through `~/.local/bin/hive`. On the older H2 workshop the same things are named `h2`, `~/.config/h2` and `H2_NAME`, and the code takes both. Tests: `python3 -m unittest test_x` inside each folder; `test_conn.RealCli` needs `H2_CORE` pointing at an H2 core and skips without it.
