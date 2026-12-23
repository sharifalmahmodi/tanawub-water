# FAQ

**Is this measured on a real Arab utility network?** No. The bundled
benchmark is the EPANET Net3 network with modelled households, and
0.3.0 adds a pre-registered cross-network check on EPANET Net2
(+30.4% worst-decile vs the strong baseline, `docs/cross-network.json`). It
proves the method under controlled, reproducible conditions; a
utility pilot with measured delivery is the next step and is not
claimed here.

**Why optimise the worst decile instead of the mean?** Mean delivery
is set mostly by hydraulics and zone-hours; rotations differ in who
gets left dry. Under heterogeneous tanks, status-quo filling lets
big tanks capture the supply. The worst decile is where IWS inequity
lives.

**Why cap concurrency at 1?** It is the strictest operational
constraint, the easiest to announce, and on the benchmark it beats
the strong baseline jointly while cap-2/4 add little (ADR 0002).

**What if we cannot control household inlets?** Use schedule-only
mode (`--rule status_quo`): the rotation alone still improves the
worst decile over the status-quo rotation; the evaluation reports
that gain separately (ADR 0003).

**Why 2-hour blocks on a 6-hour grid?** Announceability. Households
plan storage around known windows; a rotation that repeats weekly
at clock-friendly hours is worth more than a theoretically finer
schedule nobody can predict.

**Does it need WNTR/EPANET at runtime?** No. Hydraulics are cached
as subset rates at ingest time; the runtime is stdlib-only and
offline-capable.

**What does the tanker number mean?** A labelled proxy: unmet
litres expressed as tanker loads at an assumed tanker size. It is
not measured purchases or savings.
