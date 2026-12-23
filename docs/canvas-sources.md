# What Caspi can learn from Canvas

Use the personal calendar for deadline reminders. A student who already submitted an assignment may still see its deadline. Only say “submitted” or “missing” when Canvas provides that status.

## What the calendar includes

Canvas documents a [personal iCal feed](https://community.instructure.com/en/instructure/kb/articles/662804-how-do-i-view-the-calendar-ical-feed-to-import-and-subscribe-to-an-external-calendar) spanning 30 days back and 366 days ahead, with up to 1,000 items across calendars. It mixes events and assignments, excludes To Do items and [omits assignments without a due date](https://github.com/instructure/canvas-lms/blob/master/app/models/calendar_event.rb#L718-L803). The [feed controller](https://github.com/instructure/canvas-lms/blob/master/app/controllers/calendar_events_api_controller.rb#L1157-L1182) applies student-specific overrides and fetches different item types separately. Treat the documented limit as a coverage warning. A disappearing entry proves neither completion nor cancellation. On a failed refresh, show the last successful sync time and mark cached results as stale.

The following details come from the [Canvas iCal exporter](https://github.com/instructure/canvas-lms/blob/master/app/models/calendar_event.rb#L699-L808). Deployed versions can differ.

- For timed assignments, `DTSTART` and `DTEND` both represent the due time in UTC, with seconds zeroed. For ordinary events they represent the event’s start and end. [Availability dates](https://community.instructure.com/en/instructure/kb/articles/660663-what-is-the-difference-between-assignment-due-dates-and-availability-dates) separately control when Canvas accepts submissions.
- Canvas can [classify a deadline at 23:59 as all day](https://github.com/instructure/canvas-lms/blob/master/app/models/abstract_assignment.rb#L1090-L1104). A date-only `DTSTART` has no time or timezone. Preserve the date and say “Check Canvas for the exact time.”
- Entries can contain a title, course code, UID, calendar link, update timestamp, location and [optional description](https://github.com/instructure/canvas-lms/blob/master/app/models/abstract_assignment.rb#L1794-L1804). Overrides can change both UID and title. The exporter sets `SEQUENCE` to zero. Compare actual dates and titles between successful refreshes.
- The feed lacks submission status, grades and availability windows. Label a past deadline “due date passed” and keep any student-marked completion separate from Canvas status. An absent description cannot establish whether a task is locked.

## When personal API tokens are disabled

1. **Course announcements.** Where available, use Announcements → External Feeds → [RSS Feed](https://community.instructure.com/en/instructure/kb/articles/661201-how-do-i-subscribe-to-the-announcements-rss-feed-as-a-student) for each course or group. Keep notices separate from deadlines. A date mentioned in prose needs confirmation.
2. **Personal alerts.** Enable Canvas [notifications for due date changes, announcements and grading](https://community.instructure.com/en/instructure/kb/articles/387041-canvas-notifications). Even [immediate delivery can take an hour](https://community.instructure.com/en/instructure/kb/articles/662894-how-do-i-manage-my-canvas-notification-setting). Keep these alerts in each student’s own inbox.
3. **Approved API access.** For a two-user app, Canvas requires [OAuth authorization per user](https://developerdocs.instructure.com/services/canvas/oauth2/file.oauth). Request an institution-approved [scoped developer key](https://developerdocs.instructure.com/services/canvas/oauth2/file.developer_keys) for read access. [Assignments](https://developerdocs.instructure.com/services/canvas/resources/assignments) can return availability dates and, with `include[]=submission`, the current student’s [submission](https://developerdocs.instructure.com/services/canvas/resources/submissions).

## Privacy defaults

Treat [feed URLs](https://github.com/instructure/canvas-lms/blob/master/config/routes.rb#L583-L597) as secrets. Keep them out of Discord and logs. Separate each student’s cache, reminder history and delivery destination. Send private reminders by default. Share only mutually approved course details. Exclude personal events, descriptions, grades and individual status from shared channels.
