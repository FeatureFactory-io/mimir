# Mimir operations alignment, 19 December 2026

Cloud OAN takeover is pending. Keep the operator workstation online until Heimdall has qualified the cloud scheduler, alert intake, worker, identities, owner notification and recovery route in POS-05. Historical handovers below describe their recorded scope and date.

## Target and observed deployment

| Workflow | Mimir target | Observation and outstanding work |
| --- | --- | --- |
| DSP (10) | Publish the project roster, selected ADE configuration and executable Heimdall instructions. | Main at 5669da69 has an Experts replay instruction file at the repository root. It does not identify Heimdall. PR 205 proposes a Codex cloud worker skill. A published runtime revision, matching roster and unattended dispatch receipt are still required. |
| DCI (12) | Use the SAO Elastic Beanstalk design, CloudFront serving identity and separate logical databases for staging and serving. | MimirNetwork, MimirApp, MimirDns, the cutover runner and the operations stacks exist in us-east-1. CloudFront E327XORZJUU2N2 points at mimir-prod. Live SQL below identifies a shared legacy binding on the two EB slots. Keep the isolated drill separate from both slots. |
| DCD (13) | Gate the release on tests and immutable images, restore a sanitized serving copy, certify the private staging journey, then separately authorize promotion. | In run 50504111698 all four test shards and image publication passed. The protected staging job failed its serving-writer precondition. No certification or promotion receipt follows from that run. Do not relax the guard. |
| POS (169) | Heimdall owns operational readiness, including the laptop-offline drill in activity 725. | Isolated sign-in, dashboard and cold restart passed in an online preflight. Renewal, normal alert dispatch and recovery with the laptop offline remain unverified. |
| OAN (173) | Activate only qualified capabilities and retain independent fallbacks. | Two local responder LaunchAgents, work and urgent, are disabled. The checked-in event runner uses a local SQLite ledger and resumes a specific desktop thread for owner updates. Cloud intake, incident response, maintenance and improvement submission have yet to be qualified. |

## Runtime evidence

On December 19 the operator queried Django's default connection inside the running application container on each EB instance. Both returned database and principal `mimir`, the same server address, database OID 20077 and PostgreSQL start time. SSM command `e38ffa5f-f5a4-4643-b6c3-3df7f044e5c6` contains both results. An additional container on the serving host lacked the test executable. Each application container returned its SQL result. The serving slot was `mimir-prod`; the second EB slot was `mimir-idle`. The configured cutover writer is `mimir_release_writer`.

A separate private parking database, `mimir_stage_parking_mimir_prod`, uses the `mimir_stage` role. SSM command `9595951e-41c2-4d08-95bf-eab42f411eef` ran the private sign-in/dashboard journey, restarted the application container and repeated the journey. This evidence applies to the synthetic parking target. A sanitized production-copy stage still requires the archive, restore, isolation checks, migration and release-specific journey described in the SAO.

## Acceptance boundary

Keep production online. Record the separately authorized isolated staging target, immutable application revision, database provenance and sanitization evidence before injecting a fault. At handover record the event receipt, scheduler and worker run IDs, effective provider actors, unattended credential renewal, recovery action, final journey and workstation isolation interval. If delivery-worker recovery is exercised, verify completion of the original queued job. Keep affected coverage degraded until these receipts match the active bindings.

[Architecture and release design](../architecture/SAO.md) · [Fresh-copy adoption runbook](fresh-copy-cutover.md) · [Release run](https://github.com/FeatureFactory-io/mimir/actions/runs/50504111698) · [Cloud worker proposal](https://github.com/FeatureFactory-io/mimir/pull/205) · [Accepted operational qualification requirements](https://mimir.featurefactory.io/pips/120/)

## Candidate application proof

The candidate-images artifact from delivery run 50504111698 identified web image digest `sha256:4063407a69cbd5e7af91e763e840294832972ebcb8ad6ff1b24ebfd33c01c9d6` and source revision `5669da699547f4ab50fd91c5f6c8fb523c5ff42a`. Private-runner SSM command `7ae5cb16-9442-453c-8ab1-242f733e388c` used the checked-out release revision to snapshot the serving source, restore an isolated stage database, invalidate copied credentials, check the database and role, and run the candidate migrations. The deployed container passed private sign-in and dashboard checks before and after restart. The command removed the container and closed the clone to new connections. This proves the application image on a sanitized copy on the private runner. The protected EB staging deployment still requires its own passing job and journey.

## Cloud worker and playbook revision

AWS CloudFormation stack `MimirHeimdallCloudRuntime` provisions the CodeBuild project, execution role and log group. The first run authenticated as the worker and failed to invoke the model. The corrected role grants invocation on the Bedrock project as well as the selected inference profile and model. Build `f308bafb-fc05-4131-9e12-93549889aae9` ran a fresh Codex CLI session and verified the expected model response. This receipt covers dispatch and inference. GitHub actions, recovery and laptop independence have separate qualification gates.

[PIP 121](https://mimir.featurefactory.io/pips/121/) was accepted and released in Junior Edda 124.0. The POS skill now describes provisioning both managed Codex environments and project-managed Codex CLI workers. Each requires a real model turn under its workload identity before incident dispatch can be qualified.

## Private EB and cloud GitHub evidence

The separate EB application `mimir-qualification` runs environment `mimir-stage-qual` (`e-nqpq6zmmpb`). It has a private instance and an internal load balancer. The first single-instance launch requested an Elastic IP and was retired. The replacement deployment exposed an empty CSRF trusted origin during Django startup. Setting the stage loopback origin corrected it. SSM receipt `5f95099e-171e-44da-9839-a27fb934061c` verified web digest `sha256:4063407a69cbd5e7af91e763e840294832972ebcb8ad6ff1b24ebfd33c01c9d6`, source `5669da699547f4ab50fd91c5f6c8fb523c5ff42a` and sanitized database `mimir_stage_5010211be5c98b2afe09`. Private sign-in and dashboard passed before and after restarting the deployed web container.

The organization installed the FeatureFactory Mimir Heimdall GitHub App on Mimir alone. Policy 406 trusts the issuer workflow on main for schedule and dispatch events. [Issuer run 50514946609](https://github.com/FeatureFactory-io/mimir/actions/runs/50514946609) obtained an installation token through GitHub Actions OIDC and stored it in the dedicated AWS secret. The workflow is scheduled every 20 minutes. CodeBuild run `ffc01001-3027-446e-b4c2-3b8af2d96341` verified the expected bot actor and repository ID, cloned the repository and obtained a model response with its workload role. These are online qualification receipts. The actual credential-expiry interval, authorized writes and the offline incident path have separate gates.

### Isolated staging delivery

The qualification environment finished its CloudFormation update and drift detection reported IN_SYNC. Post-update command `fdc4d757-72df-4d11-9779-3015c47d3ae0` passed both private journeys on the approved release and sanitized database. The protected `Redeploy and certify isolated staging` workflow uses the existing private delivery runner. It verifies the release archive against the CI image receipt, registers a run-specific EB version, updates the version on the private EB environment after the infrastructure owner releases its bootstrap version binding, and checks the deployed revision, image, database and authenticated journey. Its AWS role trusts the single immutable tag selected when the delivery stack is deployed. The runner group must allow this exact workflow at that tag. A successful run is required before using this job for the POS-05 queued-delivery drill. The workflow redeploys the approved release on the existing qualification copy. Producing a fresh database for a new release and promoting it are owned by the fresh-copy controller.
