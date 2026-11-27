# ADR-009: Group Easee Configuration with Home Assistant Packages

**Status:** Accepted

## Current applicability

Load the complete [packages directory](../../packages). Set site and circuit values and point mappings in `easee_installation_inputs.yaml`; the named `easee_installation_point_*.yaml` packages declare runtime entities and need no site-specific configuration. Dashboard cards stay outside packages. Provider-specific tariff configuration belongs in the adapter (ADR-005).

<details>
<summary>Original decision and rationale</summary>

## Status
Accepted

## Context
The server's standard configuration, automation, and script files separate configuration domains but scatter one feature across those files. Unrelated features, including Sunny Boy templates, should remain separate and must not create duplicate root keys in a single YAML file.

## Decision
Use Home Assistant packages to group Easee configuration by responsibility. Load the package directory with `homeassistant: packages: !include_dir_named packages`, merged into the server's existing `homeassistant:` section. Keep static site mappings/defaults, site and vehicle selectors, vehicle profiles, amperage helpers (including the live setpoint), and YAML-only PV values in `easee_installation_inputs.yaml`. Keep per-session SoC numbers, runtime boolean/mode/datetime helpers, and stable wrappers in `easee_charging_entities.yaml`. Number helper bounds and initial values are fixed by Home Assistant's schema; co-locate amperage definitions with installation current limits and keep session-only values with runtime entities. Keep controller, mode, tariff, and smart-charging logic in focused packages.

Keep the server's unrelated automations, scripts, and templates in their existing locations. List-based `automation` and `template` domains can be present in separate packages and the main configuration; entity-keyed IDs must remain unique.

## Consequences
### Positive
- Easee behavior can be located by feature and package filename.
- Other features can use their own packages without mixing unrelated automations into Easee files.
- Existing Sunny Boy template configuration can remain in the main configuration.

### Negative
- The package loader must be merged into the existing server configuration rather than pasted as a second `homeassistant:` key.
- Duplicate Easee definitions in legacy server files must be removed during deployment.

### Neutral
- A standalone unrelated automation may stay in `automations.yaml` or move to a separate feature package.

## Alternatives Considered
- Continue using only shared domain files and add feature-specific include files; rejected because it does not group a feature's domains together.
- Put all Easee configuration under one giant file; rejected because the file's domain and responsibility would be unclear.

## Related ADRs
- [ADR-008: Home Assistant YAML first](ADR-008-home-assistant-yaml-first.md)
- [ADR-010: Separate schedule minima](ADR-010-separate-schedule-minima.md)


## Metadata
**Created:** 2026-11-15
**Author:** Project owner
**Related Design Docs:** [Algorithm and data flow](../algorithm.md)
**Constraints Referenced:** One root key per domain per YAML file; preserve unrelated automations and templates; keep the configuration portable.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** Medium
**Effort Estimate:** Not independently estimated; implementation work is tracked by plan phase.

</details>
