# Easee Solar Charging

Home Assistant YAML configuration for controlling an Easee EV charger with live household-power feedback.

## What is in this repository

- A live Home Assistant controller with **Default**, **Boost**, and **Solar only** modes.
- Optional Shelly button/LED controls and Home Assistant Companion App mode notifications.
- Manual vehicle and charging-session inputs, plus normalized ENGIE tariff and Open-Meteo forecast adapters.
- A 15-minute planner for target-session charging energy.
- Home Assistant packages and a Lovelace card for the setup.

The repository includes a target-session form and a planner that evaluates normalized tariff and solar intervals against vehicle and site limits.

## Documentation

- [Installation guide](docs/installation.md) — deploy the packages, configure site mappings, helpers, integrations, and dashboard.
- [Supported behavior](docs/supported-behavior.md) — what the current system does, its limits, and what is not active yet.
- [Algorithm and data flow](docs/algorithm.md) — live current-control logic, vehicle power limits, and tariff/forecast adapter contracts.
- [Smart-charging migration plan](docs/smart-charging-migration-plan.md) — phased implementation and validation gates.
- [Architecture Decision Records](docs/adr/README.md) — rationale for accepted design decisions.

## Local planner tests

The planner runs as Home Assistant YAML/Jinja and has no Python runtime dependency. To run its deterministic local tests with Python 3.10 or later:

```powershell
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests -v
```

## Safety

Home Assistant must be the only active control system for this charger. Disable any previous Node-RED Easee writes before enabling the Home Assistant controller, and disable Home Assistant writes before rolling back to another controller. See the [installation guide](docs/installation.md) for the deployment checklist.
