---
name: trip-planning
description: Plan itineraries and capture them as tasks.
tools: web_search, task_add
---

# Trip Planning

Plan a trip: the itinerary reasoning is the **smart lane**; it REUSES the gated
`web_search` for options and `task_add` to capture each itinerary item as a to-do
(read back with `task_list`). Pairs with `booking-research` (options) and
`maps-local` (routes).

## Gating (rule #6)
`web_search` is gated; `task_add` is the local vault to-do list.

## Failure modes (all spoken)
- Inherited from the reused tools — explicit spoken lines, never silent.

## TODO
- Emit a single ordered itinerary note into `vault/outputs/` for review.
