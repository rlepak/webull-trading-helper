## ADDED Requirements

### Requirement: Linux collector trading days
The Linux scheduler SHALL run from 03:00 inclusive to 20:00 exclusive America/Chicago on weekdays except published full-day NYSE closures. This rule SHALL apply to boot, timer and service starts.

#### Scenario: Closed weekday
- **WHEN** the window is evaluated at noon Chicago time on December 25, 2026 or observed Christmas on December 24, 2027
- **THEN** reconciliation requests stop and the service start condition fails

#### Scenario: Short trading day
- **WHEN** December 24, 2026 reaches 03:00 Chicago time
- **THEN** collection is eligible until 20:00 despite the early close

#### Scenario: Restart and weekend
- **WHEN** the server boots during the collection window on an ordinary trading day
- **THEN** collection starts, while a weekend boot keeps it stopped

#### Scenario: Calendar expires
- **WHEN** a weekday falls beyond published coverage
- **THEN** the scheduler warns and uses the normal weekday window
