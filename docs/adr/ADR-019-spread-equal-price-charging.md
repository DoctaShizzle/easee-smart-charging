# ADR-019: Spread Equal-Price Charging Over Available Time

**Status:** Superseded

## Current applicability

Solar opportunity cost and import prices still inform allocation, but spreading a single car evenly over equal-price slots is not a contract of the joint planner. Feasibility, eligible priority and shared limits govern contested slots (ADR-021).

<details>
<summary>Original decision and rationale</summary>

## Status
Accepted

## Context
The planner filled the lowest full-power weighted-price intervals first. This produced high current even when grid energy in later slots had the same tariff, and a full-power average could incorrectly treat grid energy as cheaper merely because a slot also contained forecast solar. The user wants lower charging rates when energy has the same price, while retaining the tariff and solar inputs and the read-only Step 4A boundary.

The session UI selects a departure minute, but the restored helper could retain seconds from the Stop reset and create an unintended partial tariff interval.

## Decision
- Normalize the session departure to the selected local minute on edits and restoration; Start, observation, and the tariff adapter's default end use that minute. Explicit tariff-adapter end times retain their supplied seconds.
- When injection is no more expensive than import, model forecast solar energy at its injection opportunity cost and the remaining slot capacity at the import price. Allocate cheaper portions first.
- Share equally priced energy over available slot durations to reduce current, keeping cheaper allocations intact. Use adjacent whole-amp levels where possible and prioritize lower-PV slots for additional equal-price energy to reduce unnecessary short sunny windows.
- When injection exceeds import, retain a full-power weighted price for the whole interval; its solar must not be bypassed by allocating the cheaper grid portion first. This approximation does not guarantee an optimal schedule for inverted prices.
- Keep the full-power weighted price and its rank as diagnostics, not as the general allocation order. Maintain the existing EV minimum-current, partial-window, energy-accounting, and vehicle/site limit contracts.
- Keep Step 4A observational. The planner does not calculate the Belgian capacity tariff or household grid peak, and Step 4B remains responsible for live control and measured-energy reconciliation.

This supersedes the full-power interval-ranking decision in [ADR-015](ADR-015-offline-yaml-energy-planner.md), while preserving its stateless YAML/Jinja planner and input validation.

## Consequences
### Positive
- Equal-price energy can be delivered at a lower current instead of filling the first eligible slots.
- Forecast solar remains an economic input, and partial slot durations are respected.
- The displayed departure no longer acquires unseen seconds from a prior helper value.

### Negative
- The gross-PV forecast excludes household load and battery behavior. Solar portions are priced over the available slot rather than the exact whole-amp active window, so actual cost and grid demand can differ.
- Inverted import/injection rates use a full-power average approximation rather than a global cost optimum.

## Alternatives Considered
- Balance only slots with identical full-power weighted scores: rejected because changing PV estimates give different scores even when their grid energy has the same price.
- Balance every slot regardless of price: rejected because it can replace cheaper solar or tariff energy with more expensive grid energy.
- Minimize the actual Belgian capacity tariff: deferred because the planner does not have the household load and billing-period peak data required to model it.

## Related ADRs
- [ADR-003: Separate the 15-minute planner from live current control](ADR-003-planner-and-live-controller.md)
- [ADR-015: Implement the energy planner in YAML/Jinja](ADR-015-offline-yaml-energy-planner.md)
- [ADR-018: Plan current targets and durations in Step 4A](ADR-018-plan-current-targets-and-durations-in-step-4a.md)


## Metadata
**Created:** 2026-11-17  
**Related Design Docs:** [Algorithm and Data Flow](../algorithm.md)

</details>
