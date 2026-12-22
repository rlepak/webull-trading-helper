## 1. Linux schedule
- [x] 1.1 Add published full-day closures to the shared Chicago window check and warn outside coverage.
- [x] 1.2 Document calendar updates and deployment without rebuilding the application.
## 2. Verification
- [x] 2.1 Test both scheduler paths offline across closures, observed dates, early closes, weekends, time boundaries, DST and expiry.
- [x] 2.2 Run strict OpenSpec validation and record results.

All 18 offline cases passed for both scheduler paths. Strict validation passed for this change. Five unrelated premarket changes lack spec deltas. Linux deployment has not been verified.
