# Prior art and market

## The problem at scale

Intermittent water supply (IWS) is the normal regime for an
estimated **1.0-1.3 billion people**; about 41% of urban piped
systems are intermittent (Hendrickson & Sela 2024, *Sustainable
Cities and Society*; systematic review of 140 studies, 36 countries,
IOP *Environmental Research Letters*). In Amman, piped water arrives
**1-2 days per week** across hundreds of zones, median household
storage is about 4,000 L, the high-scarcity side receives ~2.9 fewer
hours/week, and supply duration ranges 18-168 h/week by zone (IGC
policy brief Sep 2026; MDPI *Water* 2019 tanker-demand model, tanker
water 35-45% of commercial volume). Households pay for the gap in
tanker purchases, storage, time, hygiene interruptions and water
quality risk. Timing, predictability and buffering are policy levers
a utility controls even when total volume is fixed — that is the
decision Tanawub optimises.

## Prior art (searched sources)

- **Hendrickson & Sela (2024)**: volume-driven demand modelling and
  Bayesian optimisation of flow-control valves for equity. Research
  code, single network; no predictability objective, no household
  tank heterogeneity as a product, no operator console.
- **Doneparthi et al. (2026, npj Clean Water)**: equitable IWS
  scheduling for multi-village tank schemes (MILP + epsilon-greedy +
  voice input, 8-tank lab). Closest scheduling work; village tanks,
  not household-level heterogeneity with deficit-first filling and a
  concurrency-capped predictable rotation.
- **WNTR / EPANET (USEPA, open source)**: hydraulic simulation only;
  no IWS zone scheduling, equity or predictability optimisation.
  Tanawub builds on it at ingest time.
- Utility practice: fixed rotations set by rule of thumb and
  complaint pressure; equal-hours fairness is the usual ceiling.

Gap claimed (searched sources only, no world-first claim): an
operator platform that jointly optimises worst-decile equity and
unmet need under heterogeneous household storage, a concurrency cap,
an equal-hours floor and a fixed announceable weekly rotation, with
a no-new-hardware schedule-only mode and an Arabic console,
self-hosted and offline-capable.

## Who pays, honestly

Payers: municipal water utilities and water authorities running IWS
rotations (operations/planning budgets), and NGOs / development
programmes funding urban water equity work. The costly pain is
already paid for — tanker subsidies and purchases, complaint and
emergency-response load, non-revenue water during chaotic refills,
and political cost of visibly unequal supply. Alternatives are
consultant hydraulic studies (project-priced, one-off, no rotation
optimisation product) and generic SCADA/AMI platforms (hardware-led,
continuous-supply assumptions).

Livelihood model (assumptions, not revenue): core MIT and
self-hosted; paid deployment and network onboarding (zone/tank
survey calibration, EPANET model cleanup), pilot measurement
support, and training. Illustrative unit economics: a district
pilot priced as a fixed-fee engagement in the low thousands of USD
against consultant day-rates; support retainer per utility. No
customers, users, pilots or revenue are claimed. No buyer outreach
or payment acceptance happens without the maintainer's decision.

## Sales pack outline (prepared, not sent)

One-page problem sheet (IWS scale + Amman parameters), benchmark
result sheet with simulation disclaimer, Arabic rotation sheet
sample, pilot proposal (one district, measured delivery before/after
at equal zone-hours), deployment/security note (self-hosted, offline,
aggregate data). Every figure traces to docs/evaluation.json or a
named source above.
