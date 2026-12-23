# Caspi

Caspi is a personal Discord bot that checks Canvas for coursework, keeps a seven-day dashboard up to date and reminds you about outstanding submissions. It runs as a single-student process. Live access depends on the permissions your school grants.

[Current roadmap](PLANNING.md#current-roadmap) · [Sprint 1 checklist](https://github.com/thaeronconducto/Caspi/issues/1) · [How to delegate a task](PLANNING.md#working-together)

## Try it offline

From the repository folder on macOS or Linux, use Python 3.14 to create a local environment once.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Run the demo whenever you want to preview a sample dashboard and a 3 AM reminder.

```sh
.venv/bin/python -m caspi --demo
```

The demo prints sample coursework in Terminal and exits. It uses no credentials or network connections.

## Connect a Canvas source

Use one source per installation. The check commands print counts and send no Discord messages.

### Calendar Feed · works without a personal API token

If your school offers a [Calendar Feed](https://community.instructure.com/en/instructure/kb/articles/662804-unknown), open **Canvas → Calendar → Calendar Feed** in a desktop browser. Copy your personal HTTPS subscription link ending in `.ics`. Anyone with the link may be able to read your calendar, so keep it private.

Run the following command from the project directory. Check the school address shown, then paste the link at the hidden prompt. Caspi never saves a link entered at this prompt.

```sh
.venv/bin/python -m caspi --check-calendar
```

If the check succeeds, compare the counts with your Canvas calendar before relying on alerts. Only courses with recognizable, dated coursework in the feed are counted. To run the bot, set `CANVAS_CALENDAR_URL` in the local `.env` file described below and leave `CANVAS_TOKEN` empty. The feed must come from the configured `CANVAS_URL` site. Use a separate data directory if you change sources.

- Caspi imports dated assignments and quizzes it can identify, skips personal calendar events and watches for changed dates. Feed updates can lag behind Canvas.
- Check `/status` to compare total calendar entries with recognized coursework and see how many requirements lack an exact time. The course count covers only courses represented by that work. See [what the feed can tell you](docs/canvas-sources.md).
- The dashboard highlights the coming week and the previous seven days for review. Open `/overdue` to browse past dates from newest to oldest, eight per page. Use `/overdue page:2` for the next page. Calendar dates never establish a missed submission.
- Use `/work` and choose **done** to stop reminders locally. Past dates stay available for review while the feed includes them. Caspi cannot verify submissions or late availability from a calendar.
- A date without a time appears in the summary without an hourly alert. Announcements, messages, files, undated assignments and modules require approved API access.
- If your institution also limits calendar sharing, ask your Canvas administrator about approved integration options.

### Canvas API · for authorized personal testing

1. Confirm that the Canvas origin matches your school. Caspi defaults to `https://dlsu.instructure.com`. For another institution, set `CANVAS_URL` in your local `.env` first.
2. If your institution permits personal API testing, open **Account → Settings → Approved Integrations**. Follow the [Canvas token guide](https://community.instructure.com/en/instructure/kb/articles/662901-how-do-i-manage-api-access-tokens-in-my-user-account) to generate a short-lived token for your own account. If the button is unavailable, check with your institution.
3. Run the following command. Check the site shown before pasting your token into the hidden Terminal prompt. If `CANVAS_TOKEN` is already configured, Caspi uses that value.

```sh
.venv/bin/python -m caspi --check
```

A successful check prints the number of active courses and requirements and lists any restricted feeds. It sends no Discord messages and saves no coursework or prompted token. Compare the course count with Canvas before relying on reminders.

Keep access tokens private. Never put them in a Discord command, a GitHub issue or a screenshot. The bot makes read-only requests, but a personal token may grant wider account access. [Canvas requires OAuth for multi-user applications](https://developerdocs.instructure.com/services/canvas/oauth2/file.oauth).

## Run a private Discord pilot

1. Create your own bot in the [Discord Developer Portal](https://discord.com/developers/applications). Install it on a private test server with the `bot` and `applications.commands` scopes. Give it View Channels, Send Messages, Embed Links and Read Message History. Include Manage Channels for automatic setup. No privileged gateway intents are needed.
2. Create your local configuration with the commands below. Use a local editor to fill in the values from [.env.example](.env.example). `DISCORD_OWNER_ID` is your numeric **user** ID. The optional `DISCORD_GUILD_ID` is the test **server** ID. Keep DMs enabled for Caspi.

```sh
cp -n .env.example .env
chmod 600 .env
```

3. Start Caspi from the project folder. Keep the process running while testing.

```sh
.venv/bin/python -m caspi
```

4. In the server, run `/setup`. Review the access preview, then choose automatic channel creation or select four distinct private channels. Repeating setup reuses saved channels. Caspi defaults to DMs if it detects other potential administrator access. [Server owners and administrators can see restricted channels](https://docs.discord.com/developers/topics/permissions).
5. Compare `/dashboard` and `/status` with Canvas. If you change a token, restart Caspi. Keep your usual Canvas notifications enabled during the pilot.

## Commands

| Command | Purpose |
| --- | --- |
| `/setup` | Configure dashboard, announcements, reminders and course updates. |
| `/dashboard`, `/today`, `/week`, `/overdue`, `/recent` | Review coursework and changes. |
| `/courses` | Mute notifications for a subject while keeping its deadlines visible. |
| `/work` | View, snooze, mute or restore an item. Mark unverified work done locally. |
| `/settings` | Set recap hours and overdue reminders. |
| `/quiet`, `/pause`, `/resume` | Keep only urgent reminders, stop checks or restart. Use `days:Sat,Sun` for recurring breaks. |
| `/sync`, `/status` | Refresh Canvas or check the last successful sync and any access problems. |

Recaps run every three hours in Manila time. The 3 AM recap is silent. A separate urgent reminder can still arrive before a morning deadline. An open late submission window means Canvas may accept an upload. The instructor decides credit.

## Hosting and verification

The bot stops checking when the host sleeps. For continuous operation, run one instance on an always-on host with a private `.env` file and persistent storage. With Docker Compose, run `docker compose up -d --build` and check `docker compose ps`. The named volume stores coursework metadata and preferences. Keep that volume private.

A running bot can warn you about Canvas failures. A full host outage requires an independent monitoring service. The container health check reports stalled polling or failed access.

Run `.venv/bin/python -m unittest discover -v` for offline tests. See [testing](docs/TESTING.md), [planning](PLANNING.md) and the [glossary](GLOSSARY.md) for more detail.
