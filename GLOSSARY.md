# Caspi

Caspi helps a student notice new coursework in Discord and follow it through to submission in Canvas.

## Language

### Students and courses

**Student profile**:
One student's courses, preferences, private destinations and reminder history in Caspi. Each classmate can have a different **Deadline** for the same assignment.
_Avoid_: Server, bot account

**Announcement subscription**:
A student's choice to follow each **Announcement** in one course or group. Each subscription has its own history, even when two students follow the same course.
_Avoid_: Feed URL, course enrollment

### Coursework

**Announcement**:
A course message published in Canvas by an instructor, such as a change to the requirements for a programming project.
_Avoid_: Ping, reminder

**Deadline**:
The date and time an assignment or quiz is due for a particular student. A personal extension may give two classmates different deadlines.
_Avoid_: Closing time

**Calendar date**:
The day shown for coursework in a student's calendar. A date without a time leaves the exact **Deadline** uncertain.
_Avoid_: Confirmed deadline

**Closing time**:
The point when Canvas stops accepting attempts from the student. It can fall after the **Deadline** or be unspecified.
_Avoid_: Due date

**Submission**:
An attempt Canvas records as turned in for the student. It confirms receipt, without judging whether the student uploaded the right file or earned credit.
_Avoid_: Seen, graded

**Manual completion**:
A student's acknowledgment in Caspi that they finished work Canvas cannot verify, such as a paper hand-in. This leaves the Canvas record unchanged.
_Avoid_: Confirmed submission

**Overdue work**:
Work that remains outstanding after its **Deadline**. It may still be possible to turn it in.
_Avoid_: Closed work

### Discord

**Announcement alert**:
A notice Caspi sends to a student about an **Announcement**. Two students can receive separate alerts for the same post.
_Avoid_: Announcement, urgent reminder

**Dashboard**:
The persistent Discord message that shows the student's current coursework and updates in place.
_Avoid_: Recap

**Recap**:
A scheduled summary of work that still needs attention, including items the student has seen before.
_Avoid_: Dashboard

**Silent recap**:
A **Recap** that appears in Discord without a push or desktop notification. The channel may still show unread activity.
_Avoid_: Skipped recap

**Course update**:
A notice about newly visible or changed Canvas content, such as an **Announcement**, a new module or a moved **Deadline**.
_Avoid_: Recap

**Urgent reminder**:
A time-sensitive alert about work that may need action before the next **Recap**.
_Avoid_: Announcement

**Snooze**:
A temporary delay to reminders for one requirement. The **Deadline** stays the same.
_Avoid_: Extension

**Mute**:
A preference that silences alerts for a particular course or requirement. It leaves the work's completion status unchanged.
_Avoid_: Manual completion
