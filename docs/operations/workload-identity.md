# Heimdall workload identities

Cloud Heimdall uses AWS service roles for its Lambda, CodeBuild and Systems Manager operations. The engineering child executes in CodeBuild. GitHub operations obtain installation tokens through the dedicated GitHub App. The cloud watcher and the POS collector run independently of the workstation. See the [cloud event runbook](heimdall-events.md).

The former Mac watcher used a dedicated Roles Anywhere trust anchor and session profile. All five local jobs are disabled. The stack disables both issuance resources and retains the MimirHeimdallPOSReadOnly Systems Manager document used by cloud sampling. Sessions previously issued to the Mac watcher expire within one hour.

## Verification on 16 December 2026

* Both polls ran with an empty temporary HOME, no .aws directory, no inherited AWS credential environment, and AWS_SHARED_CREDENTIALS_FILE=/dev/null. The process retained macOS user Keychain access and the dedicated credential-process configuration. STS returned an assumed-role ARN for MimirHeimdallWatcher.
* At 16:35:26 UTC the production poll verified CloudFront's serving slot mimir-idle, revision v0.0.86, the DB and both public routes. At 16:35:27 UTC the staging poll verified mimir-prod and revision v0.0.88. Both checked their real queues, updated their existing ledgers and published fresh heartbeats. No operator logout was needed.
* Two independent credential requests obtained different temporary sessions for the same workload identity. The five installed launch agents reported the heimdall profile after restart. The scheduled collector at 16:33 UTC published 79 production, 82 staging and 8 shared database measurements. The listener's checkpoint advanced. Policy simulation denied CreateAccessKey, PassRole, the EB CNAME swap and UpdateDocument.
* The leaf expires on 16 December 2027. The scheduled collector publishes WorkloadCertificateDaysRemaining and the independent mimir-production-identity-expiry alarm warns Denis below 30 days. Missing samples are covered by the [monitoring coverage incident](monitoring-coverage.md).
