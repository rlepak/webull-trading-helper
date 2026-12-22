# Design
## Context
The timer and service ExecCondition share deploy/linux/window. The server uses UTC.
## Goals / Non-Goals
Use Chicago dates for every systemd start path. Leave standalone Java runs and early-close hours unchanged.
## Decisions
Bundle published 2026–2028 full-day dates from the [NYSE calendar](https://www.nyse.com/trade/hours-calendars) in the window script for offline operation. Evaluate date, weekday and hour from one Chicago timestamp. On closure, apply requests stop and ExecCondition declines startup. Deploy only the window script atomically and reapply the schedule without rebuilding the JAR.
## Risks / Trade-offs
Refresh the dates before 2029 and for exceptional closures. For uncovered years, warn in the journal and retain weekday collection to avoid silently losing trading days.
