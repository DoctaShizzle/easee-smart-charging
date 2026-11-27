# ADR-010: Configure Separate Inside- and Outside-Schedule Minima

**Status:** Accepted

## Current applicability

The weekly schedule selects the inside or outside minimum for Default without an active plan. The outside window is not a prohibition on surplus charging. A minimum requests capacity; it cannot override circuit limits or another protected allocation.

<details>
<summary>Original decision and rationale</summary>

## Status
Accepted

## Context
Default mode previously used one charging floor during schedule windows and always used a 0 A floor outside the weekly schedule. The user wants independent control of each schedule state.

## Decision
Use `input_number.easee_inside_schedule_min_a` while the weekly schedule is active and `input_number.easee_outside_schedule_min_a` while it is inactive. The outside minimum defaults to 0 A; a nonzero value is a hard floor and may cause grid import. Initialize both with the existing `input_boolean.easee_charging_settings_initialized` marker. Do not create a second initialization marker.

## Consequences
### Positive
- Inside and outside schedule minima can be adjusted independently.
- The default outside-schedule behavior remains unchanged at 0 A.

### Negative
- An existing installation whose initialization marker is already enabled may need the renamed inside minimum set once after migration.
- A nonzero outside minimum can cause charging and grid import outside scheduled windows.

### Neutral
- Boost and Solar-only behavior are unchanged.

## Alternatives Considered
- Keep one shared minimum and a fixed 0 A outside floor; rejected because the user requested independent settings.
- Add a separate initialization marker for the new helpers; rejected because both settings belong in the existing charging-settings initialization.
- Retain the former `easee_schedule_floor_a` ID; rejected after the user clarified that the helper itself must be renamed.

## Related ADRs
- [ADR-004: Charging mode contract](ADR-004-charging-mode-contract.md)
- [ADR-009: Home Assistant packages](ADR-009-home-assistant-packages.md)


## Metadata
**Created:** 2026-11-15
**Author:** Project owner
**Related Design Docs:** [Algorithm and data flow](../algorithm.md)
**Constraints Referenced:** Preserve existing 0 A outside default; reuse the charging-settings initialization marker.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** Low
**Effort Estimate:** Implemented as part of the controller and dashboard update.

</details>
