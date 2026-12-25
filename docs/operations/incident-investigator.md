# Alarm investigator

`mimir-oan-incident` opens one GitHub issue per alarm episode, for production and for
non-warning `mimir-staging-*` alarms. It then starts `mimir-heimdall-investigator` once for
that episode. The build reads the alarm, its history and metrics around the opening and now, the Elastic Beanstalk
environment states and (production only) public health, and posts one diagnosis on the issue.

The investigator changes nothing and has no recovery grant. The private
`mimir-qualification-healthy-hosts` alarm keeps its own recovery responder.

A build that fails is not retried. Remove the `investigation` attribute from the episode in
`mimir-heimdall-event-ledger` to run it again.

## Deploy

1. Zip `scripts/__init__.py` (if present) and `scripts/operations/`, upload it as
   `packages/incident-investigator/<SHA-256>.zip` in the operations bucket, and deploy
   `infra/operations/incident-investigator.yaml` with that `PackageDigest`.
2. Package `mimir-oan-incident` the same way as before and update
   `infra/operations/oan-incident.yaml`. Deploy step 1 first.
3. Rebuild the production observer and POS collector packages so they carry the release
   binding in `production_watch.release_matches`.

Episodes still open at deployment are investigated on the next collector cycles.
