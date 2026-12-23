# Caspi · Canvas reminders in Discord

## Current roadmap

**Direction** · Build one Discord bot with a private profile for each student. Test with one student first, then two before opening access further. Sharing a bot never implies sharing coursework.

**Where we stopped** · The first milestone was getting the personal calendar pilot running. A student connected a calendar and saw real dated coursework in Discord. The [calendar improvements](https://github.com/thaeronconducto/Caspi/commit/5874c6d9452b37feea37f60f49087e2599921eca) passed 28 offline tests. The original pilot exposed a blind spot. Old dates crowded out current work, and some dates had no time. Check the updated dashboard after restart. A date alone cannot confirm a submission.

**Next** · [Sprint 1 checklist](https://github.com/thaeronconducto/Caspi/issues/1). The student found the RSS option. The reader has yet to be built. Use one [course announcement feed](docs/canvas-sources.md) to prove delivery before collecting more. Track progress in that issue.

| Order | Outcome | Evidence needed to move on |
| --- | --- | --- |
| 1 · Announcements | One course can deliver new posts privately alongside the calendar. | Setup sends no old posts. Restarting sends no duplicates. Compare one item with Canvas and test the private destination. |
| 2 · Course controls | One student can add, mute and remove course feeds independently. | Adding a second course replays no history. A broken link leaves the other course and calendar running. |
| 3 · Two students | One bot supports two separate profiles. | The [isolation test](#one-bot-for-two-students) passes, including blocked DMs, different deadlines for the same work and independent removal. |
| 4 · Wider pilot | Make setup easier and delivery dependable before inviting more people. | Review onboarding, UI and branding. Test recovery, host monitoring, data deletion and consent before expanding beyond two. |

**Later backlog (P2)** · Personal reminder times, optional shared study summaries and notification emails. Revisit submission confirmation when an institution approves API access. Announcement feeds can ship independently.

## Working together

Start with a one-week sprint and one outcome. Agree on dates at kickoff. Each day is a suggested work session. Keep a single active task until it passes its checks or hits a named blocker.

| Priority | How we use it |
| --- | --- |
| P0 | Required to meet the current goal safely. Protect this first. |
| P1 | Useful if the P0 work is complete. Move it to the next backlog review if necessary. |
| P2 | A later idea. Record it without expanding the current sprint. |

**At kickoff**, the project owner chooses what students should be able to do, sets the priority and defines what would count as success. Codex breaks the work into small changes, names dependencies and tests them. The student tester handles school sign-in and private feed checks locally.

**Practice leading a sprint.** The project owner drafts a goal in their own words. Try “By the end of this sprint, a student can ___ even when ___. We'll show it by ___.” Pick one P0 task, delegate it and name one thing to defer. Codex checks the scope, explains a design trade-off and shows the test. At review, use the [engineering notes](docs/engineering-practice.md) to record one lesson for the next sprint.

**For a handoff**, name the task, owner, outcome, constraints and proof. Here's a sample handoff.

> Start RSS-01 in issue #1. Build only the local feed check. Test a valid feed, an empty feed and a login page with invented data. Keep credentials private and Discord silent. Show the test results and what I should verify locally.

**At the end of a session**, update the issue with what passed, a commit or test result, any blocker and the next task ID. Mark a box complete only when the stated evidence exists. Use the [task template](.github/ISSUE_TEMPLATE/development-task.md) for work that needs its own issue.

**At the end of a sprint**, demo the student outcome and decide whether to release, repeat or adjust. Then choose one way to improve how we worked. Keep any unverified live behavior visible in the backlog.

This workflow adapts the [Scrum Guide](https://scrumguides.org/scrum-guide.html) to a small project using [GitHub task lists](https://docs.github.com/en/get-started/writing-on-github/working-with-advanced-formatting/about-tasklists). The sections below record earlier decisions and the design for the shared pilot.

## The problem

Students can miss a project over a long weekend, even when Canvas sends a notification. A persistent Discord dashboard can help them spot unfinished work while late submission is still possible.

Caspi should surface a requirement even if the student never saw the original post. When they come back, they should be able to tell at a glance what they can still do.

## Round 1 decisions

| Area | Agreed direction |
| --- | --- |
| First user | Start with one personal DLSU Canvas account. Keep each student's courses, submission status, preferences and destinations separate when adding more users later. |
| Privacy | Keep everything private by default. Make sharing an explicit choice that can be changed later. |
| Coursework | Track assignments, projects, quizzes, announcements, deadline changes, newly visible files and modules. Link back to Canvas from Discord. |
| Discord | Maintain one dashboard that updates in place. Use slash commands for quick checks and settings. |
| Notifications | Send recurring recaps, announce new course content and let urgent reminders bypass the recap schedule. Round 2 sets the timing. |
| Submission | Continue reminding until Canvas confirms the student's submission. Reading a message or opening a link does not count. See [why this matters](docs/adr/0001-canvas-submission-confirmation.md). |
| Late work | Keep overdue work visible while the student can still submit. Give the student a way to turn off overdue reminders in Discord. |

The broader goal is coverage like Glxphs, including pages and other course changes. Grades, grade statistics and feedback can wait. Keep discussion and Inbox summaries private. Inbox messages and replies are a lower priority.

## The long-weekend test

Imagine a professor posts a project on Friday. It is due Sunday evening, with uploads open until Tuesday. The student misses every Discord message until Monday.

> **Programming project · Overdue, still open**<br>
> Due Sunday at 11:59 PM. Canvas shows no submission as of Monday at 9 AM.<br>
> Uploads close Tuesday at 5 PM. **Open in Canvas**

The dashboard should still show the project on Monday without requiring the student to scroll back to Friday. A confirmed submission should stop further reminders. If Canvas cannot be reached on Monday, the dashboard should make the age of its information clear.

## Round 2 decisions

### Discord and courses

Use separate channels under a Caspi category. The jobs of the four channels are agreed. The names below are examples. Decide the setup flow before researching the interface.

| Channel | Purpose |
| --- | --- |
| `#dashboard` | Keep one message updated in place. Show overdue work still open, due today, the next seven days, undated work and recent submissions. Keep closed misses available for review. |
| `#announcements` | Forward instructor announcements with a link to the original. |
| `#reminders` | Deliver scheduled recaps and time-sensitive reminders. |
| `#course-updates` | Report new assignments, quizzes, files, modules and deadline changes. Group related uploads. |

Discover every active course automatically. Let the student mute individual subjects through `/courses`. On first connection, include outstanding work even if it was posted before setup. Skip individual notifications for historical uploads and announcements.

### Schedule

Use Philippine time (`Asia/Manila`) by default. There are eight recap slots per day.

| Local time | Recap |
| --- | --- |
| Midnight | Final daily summary |
| 3 AM | Silent recap. Post the message without mentions, push notifications or desktop alerts. Unread activity can still appear. |
| 6 AM | Morning summary |
| 9 AM, noon, 3 PM, 6 PM | Regular recaps |
| 9 PM | Evening summary |

For unfinished requirements, send a reminder 24 hours before the deadline, an urgent reminder 3 hours before and an urgent reminder with a personal mention 1 hour before. When a new requirement is already urgent, alert the student on discovery. If a recap and alert coincide, avoid duplicate pings. Keep the 3 AM recap silent in all cases.

### Completion and controls

- When a deadline passes, flag overdue work. Keep it in recaps while Canvas still allows submission. Keep closed misses available for review without repeating reminders.
- Offer snooze, mute for one requirement and an account-wide switch for overdue reminders. None changes the submission record.
- Allow manual completion in Caspi for work Canvas cannot verify. Label it separately from a confirmed submission. Stop reminders for submitted or excused work. Resume when an instructor requests a redo.
- Keep discussion summaries separate from Canvas Inbox messages. Both are private. Preserve the student's unread status in Canvas.

### Availability

Prefer an always-on service that works when the student's computer is off. Allow breaks on selected days. Hosting and the exact behavior during breaks are open. No provider or budget has been selected.

## Round 3 decisions

| Decision | Agreed behavior |
| --- | --- |
| First setup | After a server invitation, run `/setup` to preview channel names and access. Offer **Create four channels** or **Use existing channels**. Check permissions before posting. Repeating setup should reuse the previous selection. |
| Shared server | Show who can read the channels, including administrators. Keep personal details in DMs when other administrators have access, unless the student explicitly chooses to share. Never fall back to a public channel. |
| Overnight urgency | If a quiz closes at 4 AM, post the 3 AM recap silently and send a separate urgent mention. Overnight, only interrupt for work due or closing before the morning recap. |
| Time away | Offer quiet days with background checks, dashboard updates and urgent alerts only. Also offer a full pause until a chosen time with no Canvas checks or alerts. Show a paused label and the last successful check. Resume with one catch-up summary. |
| Muted courses | Keep deadlines on the dashboard but suppress all alerts for a muted course. Make the effect on urgent reminders clear in `/courses`. |
| Connection failures | Show the last successful check, retain the last known work and send a private warning if access fails. On recovery, refresh the dashboard and group missed changes into one update. |

Possible additional commands include `/today`, `/week`, `/overdue`, `/settings` and `/status`. The command names are examples.

## Feasibility

- [DLSU's student FAQ](https://old.dlsu.edu.ph/offices/asist/faqs/) identifies [AnimoSpace](https://animospace.dlsu.edu.ph/) and [DLSU Canvas](https://dlsu.instructure.com/) as student entry points. The student's available integration permissions still need verification.
- Canvas documents [assignments and direct links](https://developerdocs.instructure.com/services/canvas/resources/assignments), [submissions](https://developerdocs.instructure.com/services/canvas/resources/submissions), [quizzes](https://developerdocs.instructure.com/services/canvas/resources/quizzes) and [announcements](https://developerdocs.instructure.com/services/canvas/resources/announcements). The first technical test should check what a DLSU student can read through those interfaces.
- [Canvas distinguishes due dates from availability](https://community.instructure.com/en/en/kb/articles/660663-what-is-the-difference-between-assignment-due-dates-and-availability-dates). The [individual assignment record](https://developerdocs.instructure.com/services/canvas/resources/assignments#assignment) can report whether this student can submit now. A blank closing time alone proves little. Submission availability cannot guarantee credit.
- The same [file](https://developerdocs.instructure.com/services/canvas/resources/files) or [page](https://developerdocs.instructure.com/services/canvas/resources/pages) may also appear as a [module item](https://developerdocs.instructure.com/services/canvas/resources/modules). Count it once when grouping updates. Avoid automatically following student links that can count as viewing the material.
- For [Inbox](https://developerdocs.instructure.com/services/canvas/resources/conversations) and [discussions](https://developerdocs.instructure.com/services/canvas/resources/discussion_topics), preserve the student's unread state. Retrieving an individual Inbox conversation can mark it read by default.
- [Canvas access rules](https://developerdocs.instructure.com/services/canvas/oauth2/file.oauth) distinguish testing with one's own token, where enabled, from a multi-user API app. Multiple users require OAuth and a developer key from the institution. A [calendar feed](https://community.instructure.com/en/instructure/kb/articles/662804-unknown), if available, could supply dated assignments and events. It does not establish submission status.
- Discord supports [creating channels with access rules](https://docs.discord.com/developers/resources/guild#create-guild-channel) using Manage Channels. Changing an existing channel's access rules separately requires [Manage Roles](https://docs.discord.com/developers/resources/channel#edit-channel-permissions). Setup verifies existing channels before use and leaves their permissions alone. The server owner and [administrators](https://docs.discord.com/developers/topics/permissions) can access private channels.
- Discord supports [silent messages and mention controls](https://docs.discord.com/developers/resources/message#message-flags) and [buttons that open links](https://docs.discord.com/developers/components/reference). The 3 AM recap can appear in the channel without generating a desktop or push alert.

## Reference projects

The student selected Canvas Nudge, Glxphs, chuongCode and Canvas Bot as references for the recap, course monitoring, submission reminders and dashboard respectively. These examples come from project documentation and demos. None has been tested with DLSU here.

| Example | What to look at |
| --- | --- |
| [Canvas Nudge · sample digest](https://github.com/moneychien19/canvas-nudge#readme) | A scheduled job sends one list of outstanding work to Discord every three hours. Completed items drop off. Its [design notes](https://github.com/moneychien19/canvas-nudge/blob/main/todos/spec.md) flag that overdue work can disappear from the Canvas to-do feed. |
| [Canvas LMS Discord Bot · Glxphs](https://github.com/Glxphs/canvas-discord-bot#features) | Course announcements, new files and modules, quizzes, and changes to assignments. It reminds students about unsubmitted work 24 and 6 hours before the deadline by default. |
| [Assignment Reminder Bot · chuongCode](https://github.com/chuongCode/canvas-discord-bot#readme) | A sample urgent alert links to the assignment. Reminders escalate as the due time approaches and stop after submission or the deadline. |
| [Canvas-Discord-Bot · screenshots](https://github.com/samithShetty/Canvas-Discord-Bot#announcements) | Compare the original Canvas announcement with the Discord post, then scroll down to see a daily reminder. |
| [CourseKnight · video demo](https://devpost.com/software/courseknight) | The project combines course announcements for a server with personal deadline alerts and links to Canvas. |
| [Canvas Bot · deadline screenshots](https://github.com/bachtran02/Canvas-Bot#commands) | A Discord message that updates in place keeps upcoming deadlines visible on a second monitor. |

## One bot for two students

The current app runs for one Discord user. The agreed target is one shared bot with private profiles. Build and test the following changes before enrolling a second student. Discord [administrators can access restricted channels](https://docs.discord.com/developers/topics/permissions).

1. Keep one Discord client and an allowlist of two Discord user IDs. Dispatch every command, autocomplete response and setup button to the caller's own profile. Bind each interaction to its original student and server.
2. Keep separate calendar and announcement subscriptions for each student. Give each profile its own monitor, lock, data directory, dashboard message and delivery queue. Preserve the original owner's preferences and history. A failure, pause or disconnection for one student must leave the other running.
3. Use DMs for persistent dashboards and reminders, with private command replies. Let each student finish onboarding without creating four server channels. Warn the student if DMs are blocked. Never post a private message to a shared channel as a fallback.
4. Store feed links outside Discord and Git. Explain that whoever operates a shared host can access the feeds. Allow either student to disconnect and remove their saved data. Use separate instances if that level of trust is unsuitable.
5. Offer an optional shared study summary only after both students agree. Start with counts by day. Keep titles, links, extensions and completion private. If either turns off sharing, stop publishing and remove the shared summary.

**Acceptance test.** Give two profiles the same assignment ID with different personal due dates. Mark one done, mute the other course, then restart and simulate one unavailable feed. Each student should retain their own dates, settings and history. Neither user should be able to query or autocomplete the other's coursework. A third user should see no personal data. Check DM failure, profile removal and withdrawal from sharing.

### Improve coverage before expanding

Start with one real upcoming assignment and compare its date, time and link with the student's Canvas page. In calendar mode, consider a private reminder time for date-only work and a one-time check when an upcoming item vanishes from successive successful feeds. Keep those distinct from a confirmed submission. Check a single RSS subscription locally before expanding to other courses. If falling back to Canvas notification emails, accept only selected notifications with the student's permission. Resolve conflicts by linking to Canvas for review. Moving from calendar links to a shared Canvas API application requires [per-user OAuth](https://developerdocs.instructure.com/services/canvas/oauth2/file.oauth).
