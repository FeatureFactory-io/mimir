# Mimir operations contract and evidence

## Handover

The public health check on 2026-12-15 returned healthy, database OK, revision `v0.0.86`. Delivery and promotion succeeded for commit `1bc32ef9`. The instrumentation candidate is on `feature/operations-instrumentation`. Its qualification target is the non-serving Elastic Beanstalk environment selected by CNAME at deployment time. Both physical slots run production Django settings. Use the recorded EB environment name and revision to select evidence.

[Serving health](https://mimir.featurefactory.io/health/) · [Release build](https://github.com/FeatureFactory-io/mimir/actions/runs/49592206841) · [Production promotion](https://github.com/FeatureFactory-io/mimir/actions/runs/49606355594)

## Request trace and unhandled exception evidence

A client can give support the reference on a 500 page, in an explicit JSON error response, or in the `X-Request-ID` response header. Django validates the inbound ID. The MCP HTTP client generates an ID per outbound request and propagates an active W3C trace. Galdr receives the parent span and safe support ID on dispatch. The protected log records the route pattern, status, exception type and failing code location. Application logs retain their logger, function, level and line. Free-text messages, arguments and exception payloads are omitted from the CloudWatch projection.

Use CloudWatch Logs Insights in `us-east-1`, group `/mimir/web`, over the incident window. Replace the example ID and confirm the physical slot and revision in the results.

```
fields @timestamp, environment, revision, event, logger, function, route, status_code, exception_type, error_location, trace_id, span_id
| filter support_id = "local-ops-drill-001"
| sort @timestamp asc
```

The deployment bundle connects Gunicorn workers to the ADOT collector over the internal Compose network. The collector exports to X-Ray in `us-east-1`. Root spans sample at 5%. Child spans follow the upstream sampling decision. Use the support ID for log lookup on either path. The EB instance role needs the log-stream write and X-Ray export permissions declared in MimirApp before deploying the bundle.

The local drill returned HTTP 500 and support ID `local-ops-drill-001` with DEBUG off. The collector received trace `12121212121212121212121212121212` with that support ID, HTTP 500, service version `ops-candidate` and environment `local-drill`. Its diagnostic exporter supplied the local readback. The production collector configuration also started successfully in network isolation. Integration tests exercise template failure, HTML/JSON negotiation and the Galdr thread handoff with sampled and unsampled parents.

## Metrics and feedback

Count `event = http_response` and numeric `500 <= status_code < 600`. Each Django response generates one completion event. The existing aggregate alarm and one alarm per physical EB slot use a five-minute sum greater than five and treat missing data as non-breaching. Proxy failures before Django require a separate upstream signal. Before a staging alarm drill, check subscribers of the aggregate alarm and arrange a labeled test window. Verify alarm delivery, recovery and the affected user journey.

The authenticated Feedback form and MCP report tool share the GitHub writer. The operational event `feedback_delivery` records the source and a dry-run, created or unconfirmed outcome. A created issue includes its issue number. For an unconfirmed outcome, inspect the tracker before retrying. A dry-run issue number of zero is synthetic. In local tests both entry points reached the shared writer. The staging tracker still needs independent issue readback from each entry point.

## Qualification and open findings

| Finding | Owner and completion evidence |
|---|---|
| Hosted telemetry and recovery | Heimdall verifies the deployed candidate's log stream, trace export, per-slot alarm transition, destination and recovery. During preparation, AWS CLI authentication had expired and the CloudWatch connector could not list the group. |
| Tracker replay safety | The writer has no durable submission key. A successful remote create followed by a lost response can duplicate an issue on retry. Delivery owns persistence and reconciliation. Verify a single staging issue after timeout and replay. |
| Tracker classification and attribution | A 422 from GitHub retries without labels. A label-filtered watcher can miss the resulting issue. The MCP report supports a contact-email override. Verify the tracker binding and distinguish the authenticated submitting principal from the supplied contact. |
| Operations takeover | The owner supplies release window, fallback contact, Sev 1 criteria, recovery target and any standing authority. Saga qualifies the exact release, slot, ADE and host after the staging drill. Activation, direct production hotfix authority and production promotion require their recorded decisions. |

## Edda proposals

Galdr recommended acceptance for every submitted change. Administrative disposition is separate.

- [PIP 100](https://mimir.featurefactory.io/pips/100/) gives Saga an explicit readiness assignment and links her to iteration acceptance. Artifact 400 already identifies activity 725 as its producer. The candidate supplies producer IDs in Galdr’s playbook context.
- [PIP 101](https://mimir.featurefactory.io/pips/101/) distinguishes Mimir’s shared-writer example from proof of replay-safe delivery.
- [PIP 102](https://mimir.featurefactory.io/pips/102/) makes the staging exercise use the configured alarm threshold, baseline, windows and bounded test budget.
