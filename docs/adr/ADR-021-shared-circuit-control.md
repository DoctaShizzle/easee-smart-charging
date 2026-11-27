# ADR-021: Use one circuit writer and independent charging points

**Status:** Accepted · **Date:** 2026-11-27

## Context

A circuit limit alone cannot keep one car on Solar only while another imports power on its schedule. Conversely, independent controllers could both allocate the same measured export or count the same household import toward two sessions.

## Decision

- **Configure locations, not cars.** Each enabled point has a stable key, its own vehicle selection, mode, session and card. Home Assistant needs static entity definitions, so each new key gets a copy of the point input package and stock Lovelace card, not a copy of the planner or writer. Each point can independently enable a Shelly for its buttons and indicators.
- **Allocate shared resources once.** Plan eligible sessions against one circuit and forecast-PV budget. Balanced considers both deadlines when two cars compete; larger groups use residual capacity in deadline order. A restored priority preference ranks eligible demand, not vehicles by nameplate current. A priority Solar-only car at night reserves no grid current.
- **Verify restrictions before increasing another limit.** One serialized writer owns circuit and charger commands. With multiple points it requests restrictive caps and checks fresh charger-reported limits before issuing dependent increases. A successful service call, a last-sent helper or an idle car drawing zero is not confirmation. With one installed point, the circuit limit suffices.
- **Keep estimates attributable.** Track measured delivery per point and sample household P1 once per cost interval. Split the estimated EV share using measured point energy; an unresolved split cannot produce a reliable total.

## Consequences

Adding a charger does not introduce another writer, tariff adapter or priority selector. Multi-point operation does require enabling and verifying charger-limit readback. Missing confirmation can delay charging; it must not be interpreted as proof that a car stopped. The planner does not promise a global optimum for arbitrary charger counts.

See the [installation and commissioning guide](../installation.md), [algorithm](../algorithm.md) and [charging behavior](../supported-behavior.md).
