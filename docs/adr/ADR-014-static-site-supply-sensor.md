# ADR-014: Represent Site Supply as a Static Installer Value

**Status:** Accepted

## Current applicability

The electrical supply is a shared installation fact, not a dashboard choice. The phase-mode selection describes each physical charger; it does not reconfigure the device.

<details>
<summary>Original decision and rationale</summary>

## Status
Accepted

## Context
The installed electrical system is a property of the site, not a runtime charging preference. Showing an editable selector on the dashboard exposes an installation-time value to everyday users. The installation package already represents static electrical limits, such as the 32 A charger maximum, as read-only template sensors whose YAML values are adapted by the installer.

## Decision
Represent the installed electrical system with the read-only `sensor.easee_site_electrical_system`, defined as a static template-sensor value in `packages/easee_installation_inputs.yaml`. The installer changes its YAML state to match the site supply. Do not expose this sensor on the end-user dashboard. Keep `input_select.easee_site_charger_mode` as the runtime selector that mirrors the charger's physical mode.

## Consequences
### Positive
- The installed supply is not accidentally changed through the dashboard.
- Site supply configuration follows the same installer-edited YAML pattern as other static electrical limits.
- Control logic consumes a read-only entity for the installed supply.

### Negative
- Changing the installed supply requires editing the package YAML and reloading the configuration.
- The entity ID changes from an `input_select` to a `sensor`; existing references and stale entity-registry entries may need migration.

### Neutral
- Supported supply values remain `3x220 V` and `3x400 V + N`.

## Alternatives Considered
- Keep the input-select helper and hide it from the dashboard; rejected because it remains a runtime-editable helper for an installation-time constant.
- Show the static supply sensor on the dashboard as read-only; rejected because the installation detail is not needed in the end-user UI.

## Related ADRs
- [ADR-011: Store explicit vehicle AC ceilings by supply and charger mode](ADR-011-explicit-vehicle-ac-ceilings.md)


## Metadata
**Created:** 2026-11-16
**Author:** Project owner
**Related Design Docs:** [Installation guide](../installation.md), [Algorithm and data flow](../algorithm.md)
**Constraints Referenced:** Site supply is installer configuration; the dashboard only exposes runtime controls.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** Low
**Effort Estimate:** Not independently estimated.

</details>
