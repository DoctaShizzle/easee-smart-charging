# ADR-002: Use a Direct Home Assistant Controller Cutover

**Status:** Accepted

## Current applicability

One Home Assistant writer owns both circuit and point limit commands. Neither session controls nor the planner writes to Easee. Backups and alternative controllers must not introduce a concurrent writer.

<details>
<summary>Original decision and rationale</summary>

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


## Metadata
**Created:** 2026-11-13
**Author:** Project owner
**Related Design Docs:** [Algorithm and data flow](../algorithm.md)
**Constraints Referenced:** Single active Easee writer; no shadow controller.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** Medium
**Effort Estimate:** Not independently estimated; implementation work is tracked by plan phase.

</details>
