# How to verify Caspi

The checks follow the scenarios agreed during planning.

- **Canvas to dashboard** — Replay student responses, including a missed weekend project, to verify what the student sees. This cannot verify DLSU permissions.
- **Calendar Feed** — Parse synthetic iCalendar responses and verify that personal events and subscription links stay out of Discord. A real school feed still needs a local `--check-calendar` test.
- **Clock to Discord messages** — Use Manila times to check schedules, delivery modes, routing, private alerts and recovery. This cannot test phone settings.
- **Discord setup and commands** — Exercise access rules, reconfiguration and saved settings without a server. Verify real Discord permissions in a private server before relying on notifications.

Run `.venv/bin/python -m unittest discover -v` from the project directory. No school or Discord credentials are needed.
