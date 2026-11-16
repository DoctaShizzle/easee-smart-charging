# Easee Solar Charging

Home Assistant YAML configuration for controlling an Easee EV charger with live household-power feedback.

## What is in this repository

- A live Home Assistant controller with **Default**, **Boost**, and **Solar only** modes.
- Optional Shelly button/LED controls and Home Assistant Companion App mode notifications.
- Manual vehicle and charging-session inputs, plus normalized ENGIE tariff and Open-Meteo forecast adapters.
- Home Assistant packages and a Lovelace card for the setup.

The session form currently validates and records session inputs; it does not schedule charging toward a target. Tariff and forecast data are normalized for future planning but are not connected to the live charging controller.

## Documentation

- [Installation guide](docs/installation.md) — deploy the packages, configure site mappings, helpers, integrations, and dashboard.
- [Supported behavior](docs/supported-behavior.md) — what the current system does, its limits, and what is not active yet.
- [Algorithm and data flow](docs/algorithm.md) — live current-control logic, vehicle power limits, and tariff/forecast adapter contracts.
- [Smart-charging migration plan](docs/smart-charging-migration-plan.md) — phased implementation and validation gates.
- [Architecture Decision Records](docs/adr/README.md) — rationale for accepted design decisions.

## Safety

Home Assistant must be the only active control system for this charger. Disable any previous Node-RED Easee writes before enabling the Home Assistant controller, and disable Home Assistant writes before rolling back to another controller. See the [installation guide](docs/installation.md) for the deployment checklist.
