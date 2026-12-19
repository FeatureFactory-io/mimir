# Operations Contract for isolated Mimir staging

## Service, target and release

The application owner is Denis Petelin. Heimdall owns POS-05 and responds to private staging incidents for the approved qualification exercise. The service is Mimir in AWS account `411113550285`, region `us-east-1`, application `mimir-qualification`, environment `mimir-stage-qual` (`e-nqpq6zmmpb`), instance `i-06d1513b2028ffa48`. Resolve the public CloudFront distribution `E327XORZJUU2N2` independently before acting. An ambiguous target requires escalation.

The protected GitHub workflow `qualify-staging.yml` at `mimir-cutover-qual-2` deploys the certified image `sha256:4063407a69cbd5e7af91e763e840294832972ebcb8ad6ff1b24ebfd33c01c9d6` from application revision `5669da699547f4ab50fd91c5f6c8fb523c5ff42a`. Use the live EB version label to select the original successful job and its matching AWS receipt. The protected job runs on private runner group 3. The application logs in as `mimir_stage` to its sanitized PostgreSQL copy `mimir_stage_5010211be5c98b2afe09`. A web restart must preserve this state. Recovery of lost database contents requires separate restore qualification.

## Signal, authority and recovery deadline

The critical journey is private sign-in followed by an authenticated dashboard request. CloudWatch alarm `mimir-qualification-healthy-hosts` opens the availability incident after two consecutive one-minute windows with a maximum healthy-host count below one. Missing data is breaching. Treat an ALARM as an investigation signal. Check the native transition, current serving route, private target, deployment evidence and current role before dispatch. An OK observation can be recorded directly. A confirmed outage here affects private staging. Production impact must be independently established.

During POS-05, the cloud worker can invoke the parameterless AWS Systems Manager document `MimirRecoverQualificationWeb`, version 1, SHA-256 `07faa765e4f99ae590c87eaeb1f1e38804fad8a076d104c0298ca18fcaae817b` on the bound staging instance. The document validates the actual container, approved release, DB role and TLS binding. It starts the approved container if exited, verifies the journey and returns a receipt. The worker receives a 15-minute recovery role. The repository installation identity reads the original GitHub job. A stage observation grants no production promotion, writer change, traffic shift, private runner enrollment or database mutation.

The online exercise has a 20-minute fallback timer on the staging host. The purpose is to restore the single web container even if cloud dispatch or credentials fail. The exercise permits no production outage. Record the elapsed time to actual authenticated recovery and identify who performed it. This bound applies to this exercise. It does not establish a business RTO or an RPO for database loss.

## Custody and evidence

EventBridge forwards native stage transitions to the staging inbox. Step Functions owns the original event during CodeBuild execution and one retry. The dedicated dead-letter queue retains exhausted incidents for 14 days. The application owner is the fallback decision owner. Record code, IAM, admission or dispatch failures there and verify the journey after fallback. CloudWatch delivery to a queue establishes custody only. Owner delivery and independent OAN coverage remain POS-05 qualifications.

Use the same GitHub issue for tracker-originated reports in FeatureFactory-io/mimir. Put sanitized receipts in the operations readiness record and keep restricted details in AWS. Store the original event, worker revision, protected job, nonsecret provider identities, SSM command and actual journey result. One CodeBuild incident worker runs at a time with a 15-minute timeout. The project index and isolated deployment runbook carry the broader operating and cutover evidence. [Operations index](README.md) · [Isolated qualification](isolated-qualification.md)
