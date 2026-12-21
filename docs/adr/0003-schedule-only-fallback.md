# ADR 0003: Schedule-only mode is a first-class fallback

Status: accepted, 2026-12-21.

Deficit-first filling needs a controllable household inlet (valve or
metering). Many utilities cannot assume that hardware. Tanawub
therefore optimises the rotation itself under status-quo filling as
a separate, honestly-labelled mode (`--rule status_quo`), and the
evaluation reports its gain separately from the equitable-fill gain.
The two gains must never be summed into one headline: schedule-only
is what a utility gets with no new hardware; deficit-first is what
inlet control adds on top.
