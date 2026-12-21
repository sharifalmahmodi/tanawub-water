# Security

Report vulnerabilities privately via GitHub security advisories on this
repository. Do not open public issues for exploitable flaws.

Deployment notes: set `TANAWUB_TOKEN` before exposing the API beyond
localhost; the console is read-only, but optimisation endpoints consume
CPU by design (minutes per full run) — put them behind your own rate
limiting. No personal data is stored; scenario files are aggregate.
