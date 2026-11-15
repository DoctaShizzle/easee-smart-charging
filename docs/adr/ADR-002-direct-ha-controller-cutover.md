# ADR-002: Use a Direct Home Assistant Controller Cutover

## Status
Accepted

## Context
The controller migration replaces Node-RED's Easee writes with Home Assistant writes. Running both controllers, or retaining a parallel shadow-current path, would add complexity and risk competing charger commands.

## Decision
Stop or disable Node-RED Easee writes before enabling the Home Assistant controller. Do not add a shadow-current helper or live-control toggle. At any time, exactly one active controller may write the Easee limit.

## Consequences
### Positive
- Avoids competing writers and an extra shadow-control path.
- Makes the active controller and rollback sequence explicit.

### Negative
- The direct cutover requires careful monitoring and a stop-before-start rollback procedure.

### Neutral
- A previous implementation can be recovered from the user's backup branch if needed.

## Alternatives Considered
- Run both controllers in shadow mode; rejected because the user chose a direct replacement.
- Add a second live-current helper and toggle; rejected because it would preserve an unnecessary parallel path.

## Related ADRs
- [ADR-001: Port current behavior before smart scheduling](ADR-001-port-current-behavior.md)
- [ADR-003: Planner and live controller](ADR-003-planner-and-live-controller.md)

## Implementation Notes
- [x] The Home Assistant controller writes directly after Node-RED is stopped.
- [x] Rollback guidance requires disabling Home Assistant writes before restoring another controller.

## Metadata
**Created:** 2026-11-13
**Author:** Project owner
**Related Design Docs:** [Easee Smart-Charging Migration Plan](../../smart-charging-migration-plan.md)
**Constraints Referenced:** Single active Easee writer; no shadow controller.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** Medium
**Effort Estimate:** Not independently estimated; implementation work is tracked by plan phase.
