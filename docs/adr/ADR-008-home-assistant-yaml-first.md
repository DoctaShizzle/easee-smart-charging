# ADR-008: Prefer Home Assistant YAML with a Limited Python Fallback

## Status
Accepted

## Context
The user wants the charging behavior and configuration to be managed in Home Assistant YAML. The optimizer may become too complex or brittle to express and test reliably using YAML and Jinja alone.

## Decision
Use Home Assistant automations, scripts, helpers, and template entities wherever maintainable. A small local Python component is allowed only if the planner cannot be expressed and tested reliably in YAML/Jinja. Document all non-UI setup steps in the README. Node-RED is not a target runtime dependency.

## Consequences
### Positive
- Keeps the ordinary configuration portable and visible in Home Assistant.
- Allows a focused, testable planner implementation if YAML proves unsuitable.

### Negative
- If Python is needed, it adds a local runtime and setup/maintenance burden.
- The planner's implementation language cannot be finalized until its constraints are prototyped.

### Neutral
- The live P1 and aggregate home-battery controller remains in Home Assistant either way.

## Alternatives Considered
- Implement the full planner in Python from the start; rejected because the user prefers Home Assistant YAML.
- Require the optimizer to remain in YAML regardless of maintainability or testability; rejected because correctness and reliability take priority.

## Related ADRs
- [ADR-001: Port current behavior before smart scheduling](ADR-001-port-current-behavior.md)
- [ADR-007: Manual car profiles and session UI](ADR-007-manual-car-profiles-and-session-ui.md)

## Implementation Notes
- [x] The active controller and supporting configuration use Home Assistant YAML.
- [ ] Prototype the planner in YAML/Jinja and use Python only if the safety/testability gate fails.
- [ ] Document any optional Python setup in the README.

## Metadata
**Created:** 2026-11-13
**Author:** Project owner
**Related Design Docs:** [Easee Smart-Charging Migration Plan](../smart-charging-migration-plan.md)
**Constraints Referenced:** YAML-first; no Node-RED runtime; document non-UI setup.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** Medium
**Effort Estimate:** Not independently estimated; implementation work is tracked by plan phase.
