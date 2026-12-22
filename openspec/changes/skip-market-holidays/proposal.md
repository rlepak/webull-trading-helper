# Proposal
## Why
The Linux collector starts every weekday, including dates when US equity markets are closed.
## What Changes
Skip published full-day exchange closures while preserving the Chicago collection window on trading days.
## Capabilities
### New Capabilities
- `collector-schedule` governs Linux collector eligibility.
### Modified Capabilities
None. Session labels for received events remain unchanged.
## Impact
Update the shared systemd window check, deployment documentation and offline tests. No broker calls or recording format changes are required.
