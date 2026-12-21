# ADR 0002: Cap-1 (one zone at a time) is the headline regime

Status: accepted, 2026-12-21.

An earlier overlapping rotation, designed under own-zone-only rates,
lost ~5% of its worst-decile delivery when re-scored under true
subset-rate hydraulics (all-zones-on delivers 2.6-6.8% less per zone
than own-zone-only on the benchmark). Re-optimising under a strict
concurrency cap of 1 did not merely recover the loss — it beat the
strong equal-hours deficit-first baseline jointly (worst decile and
unmet) in every scenario and seed tested, and cap-2/cap-4 relaxations
added only marginally (see docs/evaluation.json). Cap-1 is also the
easiest regime to operate and announce. It is therefore the default
and the headline; higher caps remain available as configuration.
