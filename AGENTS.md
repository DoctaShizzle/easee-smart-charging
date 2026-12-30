# Working on Easee Smart Charging

Start with the [README](readme.md) for controller behavior and the [installation guide](docs/installation.md) for what an installer copies or configures.

Prefer a permanent fix. If a change needs a temporary workaround, placeholder, transitional helper or flag, or development-only UI, explain why and what the alternatives are. Wait for explicit approval before adding it.

## Charging and installation

- Use one set of [runtime packages](packages/) for both languages. Read enabled chargers from the inventory; do not hard-code a two-charger installation.
- Store tariff adapter variants in `packages/easee_tariff_adapter_engie_*`; the installer copies exactly one into the loaded package root as `easee_tariff_adapter.yaml`.
- Preserve installer-owned values in [installation inputs](packages/easee_installation_inputs.yaml), including device mappings, enabled points, vehicle profiles and site limits, unless the task explicitly changes them. Provider-specific tariff configuration belongs in the [tariff adapter](packages/easee_tariff_adapter.yaml).
- Keep the [circuit controller](packages/easee_charging_controller_automations.yaml) as the only writer of Easee limits. Cards, notification actions and the planner must not bypass it. Circuit-limit commands send `current_p1` only; do not add separate phase overrides.

## English and Dutch

- **Dashboard change:** edit the cards directly in [EN/UI](languages/EN/UI/) and [NL/UI](languages/NL/UI/). Keep controls, visibility conditions and actions equivalent. There is no card generator or third template copy.
- **Package text change:** edit the [bilingual catalog](languages/source/strings.json). To change which entity receives a label, edit the [names template](languages/source/templates/easee_names.yaml). Run `python languages/source/build.py` from the repository root and include the regenerated resources rather than editing them by hand.
- Translate what users see, not what automations act on. Keep entity IDs, inventory keys, canonical selector values and notification action tokens stable. For example, a Dutch button can say “Alleen zonne-energie” while its action still selects `Solar only`.

## Verification

- After changing packages, cards or translations, run `python -m unittest discover -s tests -q` from the repository root. Use `python languages/source/build.py --check` to verify generated resources without rewriting them.
- Update the [installation guide](docs/installation.md) when paths, configuration or deployment steps change. Distinguish local test results from behavior verified on a live Home Assistant installation.
