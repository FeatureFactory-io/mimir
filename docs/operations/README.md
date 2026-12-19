# Mimir operations contract and evidence

[Isolated staging Operations Contract](private-stage-contract.md)

[Current Edda alignment and runtime evidence](edda-alignment.md)

[Production takeover, active responder and receipts](production-handover.md)

See the [staging operations handover](staging-handover.md) for the staging binding, activation status, measured recovery evidence and delivery-owned work.

[Fresh-copy cutover, private staging, manual intake and rollback](fresh-copy-cutover.md)

## Pre-deployment baseline

The public health check on 2026-12-15 returned healthy, database OK, revision `v0.0.86`. Delivery and promotion succeeded for commit `1bc32ef9`. At preparation, the instrumentation candidate was on `feature/operations-instrumentation`. Its qualification target was the non-serving Elastic Beanstalk environment selected by CNAME at deployment time. AWS identified `mimir-idle` as the serving slot for v0.0.86. The non-serving slot `mimir-prod` had zero EC2 instances. Both physical slots run production Django settings. Use the recorded EB environment name and revision to select evidence.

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

A Chromium check confirmed the error page displayed its response-header support ID and the home link reached HTTP 200. The local drill returned HTTP 500 and support ID `local-ops-drill-001` with DEBUG off. The collector received trace `12121212121212121212121212121212` with that support ID, HTTP 500, service version `ops-candidate` and environment `local-drill`. Its diagnostic exporter supplied the local readback. The production collector configuration also started successfully in network isolation. The separately built MCP facade called the web image over a private Docker network. Both agreed on the error support ID, and the outgoing HTTP request carried the caller’s trace context. Integration tests exercise template failure, HTML/JSON negotiation and the Galdr thread handoff with sampled and unsampled parents.

### AWS readbacks on December 15

- Production echoed the labeled health request ID `edda-ops-route-20261215-1918`. Four matching records were retrieved from the serving slot’s EB container stdout/stderr log group. The legacy dedicated group `/mimir/web` had zero log streams, 30-day retention and the filter `"HTTP/1." 5`.
- The live HTTP alarm used Average with threshold five and zero configured alarm actions. After deploying the code and infrastructure, verify the new Sum statistic and attach the owner’s selected delivery route. Alarm state alone cannot demonstrate that a responder received it.
- The IAM simulator returned implicit deny on the EB role for creating a stream and writing events to `/mimir/web`. Both X-Ray write actions were allowed. The CloudWatch grant in this branch is a hosting prerequisite.
- A local candidate using the production logging configuration wrote a controlled 500 to the dedicated AWS group `/mimir/qualification/operations-20261215` with one-day retention. CloudWatch returned four related records for `ops-qual-20261215T191855Z`. Its metric-filter test matched exactly the one completion event. The event carried the exception class and source location.

- A second candidate 500 produced support ID `ops-qual-c8fe8b2c8639`. CloudWatch readback returned its completion event and the matching trace ID. AWS X-Ray returned one segment for [the qualification trace](https://us-east-1.console.aws.amazon.com/xray/home?region=us-east-1#/traces/1-6b2192e0-348f6b88e3924241b15665b5). The Dockerized ADOT exporter sent its segment through a local relay that accepted only this trace ID and signed the AWS request with the operator session. The hosted EB role was checked separately by IAM simulation.

## Metrics and feedback

Count `event = http_response` and numeric `500 <= status_code < 600`. Each Django response generates one completion event. The deployed staging alarm uses a five-minute sum greater than five and treats missing data as non-breaching. The separately managed production alarm still has the legacy configuration documented above. Proxy failures before Django require a separate upstream signal. Before a staging alarm drill, check subscribers of the aggregate alarm and arrange a labeled test window. Verify alarm delivery, recovery and the affected user journey.

The authenticated Feedback form and MCP report tool share the GitHub writer. The operational event `feedback_delivery` records the source and a dry-run, created or unconfirmed outcome. A created issue includes its issue number. For an unconfirmed outcome, inspect the tracker before retrying. A dry-run issue number of zero is synthetic. In local tests both entry points reached the shared writer. Tracker readback also found existing [UI issue 151](https://github.com/FeatureFactory-io/mimir/issues/151) and [MCP issue 186](https://github.com/FeatureFactory-io/mimir/issues/186) with their source labels. The staging handover records the current original-thread GitHub intake binding. Upstream Feedback submission replay remains a separate writer concern.

## Qualification and open findings

| Finding | Owner and completion evidence |
|---|---|
| Hosted telemetry and recovery | The staging handover records the deployed revision, request log and X-Ray readbacks, alert delivery and recovery exercise. |
| Tracker replay safety | The writer has no durable submission key. A successful remote create followed by a lost response can duplicate an issue on retry. Delivery owns persistence and reconciliation. Verify a single staging issue after timeout and replay. |
| Tracker classification and attribution | A 422 from GitHub retries without labels. A label-filtered watcher can miss the resulting issue. The MCP report supports a contact-email override. Verify the tracker binding and distinguish the authenticated submitting principal from the supplied contact. |
| Operations takeover | The owner supplies release window, fallback contact, Sev 1 criteria, recovery target and any standing authority. The staging handover retains the historical exercise receipts. Heimdall owns the current POS-05 qualification and OAN activation decision under PIP 120. Activation, direct production hotfix authority and production promotion require their recorded decisions. |

## Edda proposals

All three PIPs reached accepted status. Every change has both Galdr and administrative ACCEPT decisions. Junior Edda v107.0 readback confirmed Saga’s updated definition and acceptance assignment, the revised tracker guidance and the threshold-aware readiness drill.

- [PIP 100](https://mimir.featurefactory.io/pips/100/) gives Saga an explicit readiness assignment and links her to iteration acceptance. Artifact 400 already identifies activity 725 as its producer. The candidate supplies producer IDs in Galdr’s playbook context.
- [PIP 101](https://mimir.featurefactory.io/pips/101/) distinguishes Mimir’s shared-writer example from proof of replay-safe delivery.
- [PIP 102](https://mimir.featurefactory.io/pips/102/) makes the staging exercise use the configured alarm threshold, baseline, windows and bounded test budget.
