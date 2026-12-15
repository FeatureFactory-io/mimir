# Staging filesystem qualification

Run `.venv/bin/python -m scripts.operations.pos.disk_qualification` from the repository root after Heimdall accepts `mimir-staging-pos-qualification-disk` on the staging SNS topic. The operator needs AWS credentials for the Mimir account, a single healthy non-serving staging instance with SSM, read access to CloudFront and Elastic Beanstalk, and permission to publish metrics and manage the qualification alarm. The target identity is pinned in the script. Recheck the serving origin and instance before changing those pins.

Each SSM command rechecks the staging role. The source creates a 16 MiB ext4 image on the staging host's memory-backed `/run`, requiring at least 256 MiB available RAM and 64 MiB free there. Every mount exists only in the command's private mount namespace. Baseline, pressure and recovery use the same filesystem UUID. The sampler reads available blocks via the POS host collector. Allocating a file on the image reduces real available capacity below 8%. Removing the file restores the measured headroom. Teardown removes the image and the qualification alarm.

CloudWatch evaluates `Mimir/POS / FilesystemFreePct` under the `PhysicalSlot` and unique `Qualification` dimensions. The qualification uses one 60-second minimum below 8%. The standing capacity alarm uses two 300-second periods and role-level dimensions. Stopping publication on this disposable series should eventually produce `INSUFFICIENT_DATA`. The separate standing telemetry alarm has its own heartbeat and paging policy.

Record the SSM IDs, filesystem UUID, measured free and total bytes, CloudWatch transition timestamps, successful SNS actions, Gmail message IDs, event intake and actual chat receipts. The first OK after creating the alarm is baseline. Use the later ALARM-to-OK transition as recovery evidence. Confirm that CloudWatch removed the exact qualification alarm and that SSM cleanup succeeded. An isolated ext4 exercise establishes the disk signal and staging delivery path. Certification of the ordinary collector schedule, standing capacity alarm, root disk, RDS and telemetry-loss paging each needs its own evidence.

## Telemetry-loss paging

Run `.venv/bin/python -m scripts.operations.pos.telemetry_qualification` after the receiver accepts `mimir-staging-pos-qualification-telemetry`. It uses an independent collector which obtains live kernel uptime from the same non-serving EC2 instance using SSM. Each successful read publishes `TelemetryHealthy=1` on its own qualification dimension and logs both the SSM ID and the host sample time. The collector exits and joins after its initial OK. CloudWatch must evaluate the absence of new datapoints as breaching, send the staging incident, then return to OK when a newly started collector publishes a successful read. The fixture evaluates one 60-second period. The standing telemetry alarm uses three 300-second periods. Store the timestamped collector lifecycle and SNS, Gmail and chat receipts together. The drill leaves the operational collector running throughout.

## Hosted evidence, 15 December 2026 UTC

The non-serving physical slot was `mimir-prod`, instance `i-034f9af945f5a6d7e` on EB revision `v-feature-operations-instrumentation-fdb2049-r328`. The public CloudFront origin resolved to `mimir-idle` on `v-v0.0.86-1bc32ef-r326`. Both public journeys and database probes returned healthy during the exercise.

The disk run used dimension `Qualification=b1b008e8bf704cc98de5bd9fd0d0458c`. All three observations came from filesystem UUID `4615d792-58a4-413a-a801-c0685221ec0f`, with 14,410,752 total bytes and 4,096 total inodes.

| Phase | SSM command | Free bytes | Free inodes | Free space | CloudWatch transition UTC |
| --- | --- | ---: | ---: | ---: | --- |
| Baseline | `c2d75d0c-1977-4e74-8789-596fb41351fe` | 14,061,568 | 4,085 | 97.58% | Initial OK 21:46:10.517 |
| Pressure | `b1026f9c-5ed3-4fa2-9c92-67d8cfad1398` | 900,096 | 4,084 | 6.25% | ALARM 21:47:10.516 |
| Recovery | `48f469be-6bac-42a4-b7e7-087c06b371de` | 14,061,568 | 4,085 | 97.58% | OK 21:48:10.518 |

| Disk notification | SNS ID received by staging | Gmail message | Codex chat receipt and operational acknowledgement UTC |
| --- | --- | --- | --- |
| ALARM | `627fa59d-1bf0-53cc-aa10-c606ac6e8e56` | `1a27bac7f8beedb5` | 21:47:59 |
| Recovery | `7f43e2e3-b8c1-5626-8b4f-81780f1b081f` | `1a27bad6e4e4de50` | 21:49:48 |

With disk samples withheld, CloudWatch entered `INSUFFICIENT_DATA` at 21:54:10.517 UTC. SSM cleanup `eb558d0d-f377-43c0-9b16-0f8e92f7dd33` succeeded. A separate SSM readback, `ca121998-ff45-42c3-91e8-c9a1c908673b`, confirmed the exercise directory was absent. An independent alarm lookup returned zero matching alarms. The normal staging and production `TelemetryHealthy` series each published 1 at 21:50 UTC.

The telemetry collector used `Qualification=1910bc9a2b6b4f11b211f87e34234370`. Its last pre-stop SSM command `65b3a4c7-6003-4c7c-91b6-508b6f3d976b` read kernel uptime at 21:48:03.979. The collector stopped and joined at 21:48:12.353. At 21:55:05.250 CloudWatch entered ALARM and reported one missing datapoint treated as breaching. Detection took 6 minutes 52.897 seconds from the recorded stop. After starting at 21:55:07.946, SSM command `ac55ba84-954d-4dc6-8beb-61be62bb1f20` read uptime of 7,925.10 seconds at 21:55:09.303. The collector then published a healthy sample to the same dimension. The role-level collector remained active during this interruption.

At 21:56:05.237 UTC CloudWatch returned to OK on a measured minimum of 1. The operator verified home, sign-in and database health on staging and production. The disposable collector terminated and CloudWatch recorded deletion of its alarm at 21:56:08.415. A subsequent AWS lookup returned zero matching qualification alarms.

| Telemetry notification | SNS ID received by staging | Gmail message | Codex chat receipt and operational acknowledgement UTC |
| --- | --- | --- | --- |
| Missing source ALARM | `bb1824f6-ce1b-5129-b282-476d77623432` | `1a27bb3bfe351e05` | 21:56:08 |
| Restored source OK | `28e8d837-5b09-5ad8-a99b-bbace2bcf100` | `1a27bb4ace7b172c` | 21:56:41 |
