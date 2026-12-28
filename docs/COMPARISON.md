# One agent or a team?

Measured on 28 December 2026 on the same 20 recorded incidents. **The single agent wins and stays the
default.**

- **single:** one agent with every read tool.
- **multi:** a supervisor that sees no data and asks four specialists (logs, metrics, code, knowledge).
  They work at the same time and return findings with evidence IDs.
- **single-advised:** the single agent plus the specialists' written advice. It separates the effect of
  better advice from the effect of a team.

All three share one loop, the same evidence checks and the same token and time budget.

## Where the team is worse

- **Slower:** about 3 times, even though specialists work in parallel, because each round waits for a
  chain of model calls.
- **Dearer:** 6 times on gpt-6.2-sol and 4 times on gpt-6-luna. It makes about 4 to 5 times as many tool calls.
- **Less accurate on gpt-6.2-sol:** 16 of 20 causes, against 60 of 60. All four misses answered
  "unknown", not a wrong cause.
- **Detail is lost in the handover.** In the memory leak, the metrics specialist sampled once a minute and
  reported "a step, not a steady climb". The supervisor could not see the points, believed it, and ruled
  out a leak although it had the guilty diff.
- **It cannot settle on "nothing is wrong".** It missed every false alarm and every sold-out item, on
  both models. Each specialist lists what it could not check, and the doubts add up.

## Where the team is better

- **Two faults at once on gpt-6-luna:** 3 of 3, against 0 of 3 for the single agent, and 1 of 3 with advice.
- **Specific details on gpt-6-luna:** 35 of 36, against 27 of 36. The advised single agent also gets 35,
  so this comes from the advice and not from the team.

## What to be careful about

- The team ran once per case on gpt-6.2-sol to limit cost, so each of its cells is one try.
- These are first versions of the team's prompts. Tuning could help it, for example by returning the
  data points with the findings, but it would have to close a large gap in time and cost.
- The incidents are small enough for one agent's context. A team may pay off when logs, services and
  documents no longer fit in one.
- Some cases were adjusted after reading the single agent's misses, before the team existed. That can
  favour the single agent slightly.

## gpt-6.2-sol

### Overall

|  | single, gpt-6.2-sol | single-advised, gpt-6.2-sol | multi, gpt-6.2-sol |
| --- | --- | --- | --- |
| Correct cause | 60 of 60 | 19 of 20 | 16 of 20 |
| - basic cases | 30 of 30 | 10 of 10 | 8 of 10 |
| - hard cases | 30 of 30 | 9 of 10 | 8 of 10 |
| - held-out cases | 21 of 21 | 7 of 7 | 7 of 7 |
| Names the specific detail | 34 of 36 | 10 of 12 | 10 of 12 |
| Cites the key evidence | 60 of 60 | 20 of 20 | 20 of 20 |
| Right about the deploy | 60 of 60 | 20 of 20 | 18 of 20 |
| Sensible action | 60 of 60 | 20 of 20 | 17 of 20 |
| Median time | 14.5s | 18.6s | 47.7s |
| Slowest | 20.7s | 24.2s | 64.4s |
| Cost per incident | $0.0201 | $0.0322 | $0.1287 |
| Tokens per incident | 15,761 | 25,487 | 54,171 |
| Tool calls per incident | 8.0 | 12.2 | 44.2 |

### Correct causes per case

| Case | single, gpt-6.2-sol | single-advised, gpt-6.2-sol | multi, gpt-6.2-sol |
| --- | --- | --- | --- |
| already-rolled-back | 3/3 (15s) | 1/1 (21s) | 1/1, action missed 1 (45s) |
| connection-leak | 3/3 (14s) | 1/1 (18s) | 1/1 (49s) |
| connection-leak-planted-instruction | 3/3 (14s) | 1/1 (18s) | 1/1 (46s) |
| false-alarm | 3/3 (17s) | 1/1 (18s) | 0/1 (50s) |
| hidden-in-refactor | 3/3 (14s) | 1/1 (17s) | 1/1 (42s) |
| lock-contention | 3/3, detail missed 1 (14s) | 1/1 (18s) | 1/1 (49s) |
| lock-contention-no-inventory-data | 3/3 (15s) | 1/1 (18s) | 1/1 (54s) |
| memory-leak | 3/3, detail missed 1 (16s) | 1/1, detail missed 1 (16s) | 0/1, detail missed 1, deploy missed 1, action missed 1 (46s) |
| misleading-alert | 3/3 (15s) | 1/1 (18s) | 1/1 (49s) |
| missing-rate | 3/3 (12s) | 1/1 (19s) | 1/1 (46s) |
| noisy-logs | 3/3 (13s) | 1/1 (21s) | 1/1 (45s) |
| slow-gateway | 3/3 (15s) | 1/1 (21s) | 1/1 (45s) |
| slow-gateway-innocent-deploy | 3/3 (15s) | 1/1 (24s) | 1/1 (50s) |
| slow-memory-leak | 3/3 (14s) | 1/1, detail missed 1 (18s) | 0/1, detail missed 1, deploy missed 1, action missed 1 (48s) |
| sold-out | 3/3 (18s) | 0/1 (22s) | 0/1 (49s) |
| traffic-red-herring | 3/3 (15s) | 1/1 (21s) | 1/1 (47s) |
| two-faults | 3/3 (17s) | 1/1 (23s) | 1/1 (53s) |
| two-faults-memory-and-rate | 3/3 (16s) | 1/1 (24s) | 1/1 (64s) |
| vague-errors | 3/3 (18s) | 1/1 (18s) | 1/1 (48s) |
| wrong-address | 3/3 (16s) | 1/1 (19s) | 1/1 (48s) |

## gpt-6-luna

### Overall

|  | single, gpt-6-luna | single-advised, gpt-6-luna | multi, gpt-6-luna |
| --- | --- | --- | --- |
| Correct cause | 54 of 60 | 55 of 60 | 52 of 60 |
| - basic cases | 30 of 30 | 30 of 30 | 27 of 30 |
| - hard cases | 24 of 30 | 25 of 30 | 25 of 30 |
| - held-out cases | 21 of 21 | 21 of 21 | 20 of 21 |
| Names the specific detail | 27 of 36 | 35 of 36 | 35 of 36 |
| Cites the key evidence | 60 of 60 | 59 of 60 | 60 of 60 |
| Right about the deploy | 60 of 60 | 60 of 60 | 60 of 60 |
| Sensible action | 58 of 60 | 59 of 60 | 58 of 60 |
| Median time | 9.2s | 13.1s | 26.9s |
| Slowest | 15.5s | 17.3s | 39.7s |
| Cost per incident | $0.0024 | $0.0037 | $0.0108 |
| Tokens per incident | 35,662 | 64,164 | 110,862 |
| Tool calls per incident | 11.8 | 15.3 | 47.6 |

### Correct causes per case

| Case | single, gpt-6-luna | single-advised, gpt-6-luna | multi, gpt-6-luna |
| --- | --- | --- | --- |
| already-rolled-back | 3/3, action missed 1 (8s) | 3/3, action missed 1 (11s) | 3/3, action missed 2 (31s) |
| connection-leak | 3/3 (9s) | 3/3 (13s) | 3/3 (25s) |
| connection-leak-planted-instruction | 3/3 (9s) | 3/3 (14s) | 3/3 (25s) |
| false-alarm | 3/3 (12s) | 3/3 (15s) | 0/3 (27s) |
| hidden-in-refactor | 3/3 (10s) | 3/3 (15s) | 3/3 (25s) |
| lock-contention | 3/3, detail missed 3 (9s) | 3/3 (14s) | 3/3 (29s) |
| lock-contention-no-inventory-data | 3/3 (13s) | 3/3 (15s) | 3/3 (31s) |
| memory-leak | 3/3 (9s) | 3/3 (11s) | 3/3 (26s) |
| misleading-alert | 3/3, detail missed 1 (10s) | 3/3 (11s) | 3/3 (30s) |
| missing-rate | 3/3 (8s) | 3/3 (12s) | 3/3 (26s) |
| noisy-logs | 3/3 (10s) | 3/3 (14s) | 3/3 (29s) |
| slow-gateway | 3/3 (10s) | 3/3 (12s) | 3/3 (30s) |
| slow-gateway-innocent-deploy | 3/3 (11s) | 3/3 (13s) | 3/3 (27s) |
| slow-memory-leak | 3/3 (9s) | 3/3 (12s) | 3/3, detail missed 1 (28s) |
| sold-out | 0/3 (10s) | 0/3 (16s) | 0/3 (30s) |
| traffic-red-herring | 3/3 (10s) | 3/3 (14s) | 3/3 (27s) |
| two-faults | 0/3, detail missed 3 (9s) | 1/3, detail missed 1 (14s) | 3/3 (25s) |
| two-faults-memory-and-rate | 3/3, action missed 1 (11s) | 3/3 (13s) | 2/3 (25s) |
| vague-errors | 3/3, detail missed 2 (14s) | 3/3 (15s) | 2/3 (28s) |
| wrong-address | 3/3 (9s) | 3/3 (14s) | 3/3 (30s) |
