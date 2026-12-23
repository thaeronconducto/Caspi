# Learning software design through Caspi

Choose one rule from the [current sprint](../PLANNING.md#current-roadmap). Describe a situation a student could recognize. Name the part of Caspi that has the facts to decide, then show what would go wrong if the decision lived elsewhere.

## Milestone 1 · What can a date tell us?

**Implemented.** Imagine a lab listed for Monday with no time. At 11:59 PM in Manila it still belongs to Monday. On Tuesday its calendar date has passed. Whether the student submitted the lab is a separate question.

| Decision | Who knows enough? | Evidence |
| --- | --- | --- |
| Has the calendar date passed? | [`Task.past(now)`](../caspi/core.py) knows whether the entry has a precise time. | [Last-minute and past-date tests](../tests/test_calendar.py) |
| Did this student mark the work done locally? | [`State.status(task)`](../caspi/core.py) combines the task's recorded status with the student's personal choice. | [Manual completion tests](../tests/test_flow.py) |
| Can we call this a submission? | Only the student's Canvas record supplies that evidence. | [Submission decision](adr/0001-canvas-submission-confirmation.md) |

This is **Information Expert**. The dashboard and reminder rules can both ask the task whether its date has passed. If each calculated that independently, they could disagree during the last minute of the day.

## Sprint 1 · Who knows a post is new?

**Proposed for [RSS-04](https://github.com/thaeronconducto/Caspi/issues/1).** The calendar has synced for a week. A student now follows a course with two existing announcements. [The current monitor](../caspi/service.py) uses a general last-check timestamp to recognize an initial sync. Using that timestamp alone for RSS could make both old posts look new.

**Domain-driven design.** In the [glossary](../GLOSSARY.md), the announcement is the instructor's post, the subscription belongs to the student and the alert is what Caspi sends. An announcement can keep its identity through a title edit. Its publication time is a value. Two posts can share that time and still be different announcements.

**Information Expert.** The subscription knows which posts this student has encountered in this course. Give it the decision about whether a post is new. Let the feed reader validate and translate input, the monitor coordinate the check and the [Discord adapter](../caspi/delivery.py) deliver the alert privately. Keep a failed delivery eligible for retry even if the post is already known.

### Examples to test before implementing the rule

| Situation | Expected result |
| --- | --- |
| The first successful read contains A and B. | Record both silently, even if the calendar has synced before. |
| The first successful read is empty. The next contains C. | Send one alert for C. An empty first read still counts. |
| The first read fails. A later successful read contains A and B. | The failure establishes no history. Record A and B silently on success. |
| C arrives after setup. Delivery fails once, then succeeds. Caspi restarts. | Retry the pending alert. Do not replay the successful delivery on an ordinary restart. |
| A second student follows the course after C appears. | Their first read is silent. The first student's history stays intact. Test this again in the two-student pilot. |

## How to practice during development

- **Defensive programming and encapsulation.** For RSS-01, reject a login page before changing any history. Keep the subscription's collection of known posts private. Pass a copy or immutable values when a caller needs a snapshot.
- **Test-driven development.** Start with one example above. See it fail for the intended reason, make the smallest change that passes, run the suite and refactor while it stays green. Keep the first test independent of the network.
- **Choose evidence for the risk.** A domain unit test proves the decision. A Discord test double can show which alert was attempted. A save and reload in a temporary directory checks persistence. A student still needs to verify the live destination.
- **Keep the design small.** A read-only status check should leave delivery history unchanged. For the shared pilot, test two simultaneous checks and loading an older profile before deciding what locking or storage changes are justified.

## Sprint review

The project owner explains the rule in their own words. The implementer shows a test that would catch a broken version. Add a short entry here when a decision is worth carrying forward.
>
> **Milestone or task** · What was the student trying to do?
>
> **Decision** · Which part had the facts, and what alternative did we consider?
>
> **Evidence** · Which test or demo supports the decision? What remains uncertain?
>
> **Next sprint** · What would we change about our approach?
