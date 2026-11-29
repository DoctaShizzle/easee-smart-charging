# Easee Solar Charging

Home Assistant YAML/Jinja configuration for controlling Easee EV chargers on **one circuit** with live household-power feedback and optional persistent charger priority.

## What is in this repository

- One Home Assistant writer for the circuit and its charger caps; each point has its own **Default**, **Boost**, and **Solar only** modes.
- Optional Shelly buttons and indicators per charger, plus Home Assistant Companion App mode notifications.
- Manual vehicle and charging-session inputs, plus normalized ENGIE tariff and Open-Meteo forecast adapters.
- A joint 15-minute planner for competing target sessions; Balanced or one named charger can have priority.
- One installer-editable charger inventory, a shared Lovelace overview, and a stock card template to paste once per point. Example keys: **primary**, **secondary**.

The repository includes a target-session form and a planner that evaluates normalized tariff and solar intervals against vehicle and site limits.

**English / Nederlands:** both installations use the same [controller packages](packages/). Choose the dashboard cards and text resources for your installation language using the [installation table](docs/installation.md#1-deploy-one-package-directory). No custom Lovelace cards or translation service are required.

## Documentation

- [Installation guide](docs/installation.md) — deploy the whole [packages directory](packages), edit [the installation inputs](packages/easee_installation_inputs.yaml), and paste the overview and per-charger cards. For one charger, disable `secondary` in the inventory; no package needs removing.
- [Supported behavior](docs/supported-behavior.md) — charging modes, sessions, priority and limits.
- [Algorithm and data flow](docs/algorithm.md) — live current-control logic, vehicle power limits, and tariff/forecast adapter contracts.
- [Architecture decision records](docs/adr/README.md) — design choices, their rationale and which decisions still apply.
- [Migration plan](docs/smart-charging-migration-plan.md) — phase history and outstanding live acceptance checks.

## Local regression tests

Each installable language folder contains its message dictionary, entity names and editable cards: [English](languages/EN/) or [Dutch](languages/NL/). Edit cards directly in that language's `UI` folder. There is no third card template or build step. When changing a control, update both cards with the same entity IDs, actions and visibility conditions.

Edit charging logic in [packages](packages/) and package messages and entity labels in [strings.json](languages/source/strings.json). The [source folder](languages/source/) is for maintainers; do not copy it into Home Assistant. Run `python languages/source/build.py` to regenerate the package text resources, or `python languages/source/build.py --check` to verify them. Neither command writes dashboard cards or controller packages.

Charging runs as Home Assistant YAML/Jinja and has no Python runtime dependency. To test its planner, provider adapters, sessions and writer locally with Python 3.10 or later:

```powershell
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests -v
```

The suite exercises both one- and two-point fixtures. It also runs the writer against the inventory selected in your installation inputs, substituting a simulated device for the uninstalled secondary. To rehearse the deployment change, copy the working tree, enable Secondary **only in the copy**, and repeat the same command there. These tests use no credentials or Easee services: charger-limit acknowledgements and service failures are simulated. They do not replace commissioning.

## Safety

Only one controller may write Easee limits on the circuit. Disable competing writers and verify charger-limit readback during [commissioning](docs/installation.md#5-commission-before-unattended-use).
