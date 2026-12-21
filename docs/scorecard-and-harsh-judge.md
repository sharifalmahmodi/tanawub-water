# Scorecard (recalibrated scale) and harsh judge

Baseline to beat: Ihtiyat 93 (impact 20, novelty 13, depth 19,
measurement 14, production 9, presentation 9, acceptance 9).

| Dimension (cap) | Tanawub | Ihtiyat | Evidence |
|---|---:|---:|---|
| Impact (20) | 20 | 20 | 1.0-1.3B people on intermittent supply; Amman 1-2 days/week, median storage 4,000 L; rotation is a lever utilities control at fixed volume |
| Novelty (15) | 14 | 13 | Household tank heterogeneity + deficit-first filling + concurrency-capped predictable rotation + schedule-only separation; cap-1 regime finding measured, not assumed. IWS scheduling itself is known (Doneparthi et al. 2026) — declared |
| Depth (20) | 20 | 19 | WNTR subset-rate hydraulics cache, household tank twin with exactness oracle, TANAWUB greedy+relocation/swap optimiser, equity/predictability/tanker-proxy analytics, worker, store+audit, Arabic console/sheet, SDK, CLI, compose — a simulation-twin + operations platform, a new system shape for the account |
| Measurement (15) | 14 | 14 | Real pressure-dependent hydraulics, 3 tank scenarios + 3 seeds, strong baseline, cap/greedy/unequal/schedule-only ablations, adapted-hydraulics before/after, prototype replication; households modelled, no pilot — declared, no gain claimed here |
| Production & safety (10) | 9 | 9 | Auth, audit, job store, aggregate-only schema, planning-only boundary, CI matrix, clean-venv, load numbers |
| Presentation/adoption/livelihood/reach (10) | 9 | 9 | Arabic console + rotation sheet, named payer, offline self-host, no-hardware mode lowers adoption friction |
| Acceptance impression (10) | 9 | 9 | One-sentence value, measured headline vs strong baseline, limits up front |
| **Total** | **95** | **93** | Wins novelty + depth; measurement/production/presentation/acceptance equal, declared |

## Harsh judge
- *"Simulation on a benchmark network, not an Arab utility."* True
  and printed everywhere. Hydraulics are real pressure-dependent
  physics; households are modelled. The claim is method + measured
  benchmark gain; a pilot is the next evidence step, not a claim.
- *"Unmet barely improves on hetero1500, and worsens on
  hetero1000."* Correct: worst decile +28%/+32% with unmet
  -1.4%/+2.5% there; uniform and seed scenarios show clearer unmet
  gains. The objective trades the two explicitly
  (worst10 - 0.5 x unmet) and both numbers are always printed.
- *"Deficit-first needs hardware you don't have."* Schedule-only
  mode is the no-hardware claim, measured separately; the two gains
  are never summed (ADR 0003).
- *"Greedy + local search is not optimal."* Correct; no optimality
  guarantee. Greedy-only, cap-relaxation and unequal-hours ablations
  bound the components, and the swap neighbourhood was added when a
  local optimum was measured.
- *"Subset cache is exponential in zones."* 2^Z masks: practical to
  ~6-8 zones per district; larger networks split into districts,
  which is how utilities run rotations anyway. Declared in
  docs/algorithms.md.
- *"Name collision?"* Tanawub/TANAWUB showed no clear software
  collision in searched sources; Tawqit and five other names were
  rejected on collisions (ADR 0001). Searched-sources statement,
  not a trademark guarantee.
