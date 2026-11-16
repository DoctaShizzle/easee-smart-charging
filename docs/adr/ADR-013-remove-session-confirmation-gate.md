# ADR-013: Remove the Session-Input Confirmation Gate

## Status
Accepted

## Context
The Step 2 session form required users to confirm its visible values with a separate boolean before Start could record a session. That boolean duplicated the explicit Start action and added state that had to be cleared whenever relevant inputs changed.

## Decision
Remove the separate session-input confirmation boolean and all gates, reset actions, and UI controls that depend on it. Keep validation in the Start script and keep disarming an active session when relevant session, site, or vehicle-profile inputs change. Do not introduce temporary or transitional workarounds, placeholders, helpers, flags, or development-only UI without explicit user approval.

## Consequences
### Positive
- The session form has one clear user action to start a validated session.
- There is no separate confirmation state to become stale or require cleanup.

### Negative
- There is no second confirmation step between entering session details and starting the session.

### Neutral
- The session inputs remain record-only until target-based planning is implemented; the existing live charging controller remains unchanged.

## Alternatives Considered
- Keep the confirmation boolean and require reconfirmation after edits; rejected because it adds a redundant temporary state gate.

## Related ADRs
- [ADR-007: Use manual car profiles and a dashboard session form](ADR-007-manual-car-profiles-and-session-ui.md)

## Implementation Notes
- [x] Remove the confirmation helper, script conditions/actions, and dashboard control.
- [x] Preserve session validation and active-session invalidation after edits.
- [ ] Validate configuration and session behavior on the deployed Home Assistant instance.

## Metadata
**Created:** 2026-11-16
**Author:** Project owner
**Related Design Docs:** [Smart-charging migration plan](../smart-charging-migration-plan.md)
**Constraints Referenced:** Keep the existing live controller as the only Easee limit writer; do not add unapproved temporary measures.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** Low
**Effort Estimate:** Not independently estimated.
