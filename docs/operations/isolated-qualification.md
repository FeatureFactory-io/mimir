# Private EB staging qualification

During first adoption the serving EB slot can still use the legacy database writer. The ordinary staging controller stops on that binding. Use a separate EB application for hosted qualification while the serving site stays online. Promotion continues to require the normal protected release, writer fence and role checks.

## Target

Deploy the [host stack](../../infra/operations/qualification-host.yaml) in the Mimir VPC. This creates the `mimir-qualification` application, an instance profile and an internal load balancer security group with no inbound clients and a host security group that accepts HTTP only from that balancer. The host reaches PostgreSQL on the database security group and AWS services over HTTPS. Keep the host on the private subnet and verify its actual security groups after launch.

Prepare a distinct stage database using the cutover controller's snapshot and private restore functions. Verify invalidated account passwords, sessions, API tokens and email verification records. Migrate with the exact CI image digest. Put the stage-only DSN, disposable Django signing key and stage tester key in SecureString parameters below `/mimir/qualification/runtime/`. Keep the serving writer and controller credentials outside this application.

Register a release bundle under the qualification application. Substitute the web image by digest in the standard Compose template, include its collector configuration, EB extensions and platform hooks. Identify both the application source revision and bundle revision when they differ. Upload the bundle beneath the EB bucket's `qualification/` prefix.

Deploy the [environment stack](../../infra/operations/qualification-environment.yaml) with the registered version label, image's source revision, migrated stage DB name, approved platform and private network bindings. Verify the app has no public route, the stage settings refer to the exact clone and the serving distribution still resolves its prior origin. Through SSM, inspect each deployed web container's image, effective database, principal and revision. Run the private sign-in/dashboard journey and repeat after a container restart. Preserve the run, receipts and results in the readiness record. A successful private stage qualifies that revision and target. The protected two-slot promotion path has its own acceptance evidence.

The [qualification journey](../../infra/operations/qualification-journey.yaml) is a parameterless SSM document. Grant its invocation only against instances of the private qualification environment. It checks the deployment environment, staging mode and stage role before exercising the application. It records the image, source revision and database name and repeats the sign-in and dashboard checks after a verified container restart.

### Recovery on the dedicated private EB environment

For `mimir-stage-qual` the parameterless Systems Manager command `MimirRecoverQualificationWeb` accepts a single release and sanitized database. Its source is [the stage web recovery module](../../scripts/operations/stage_web_recovery.py). Render the CloudFormation template with `python3 scripts/operations/stage_web_recovery.py template` and deploy it to `MimirQualificationRecovery`. Bind the caller to the reviewed document version, hash and current private instance. Before dispatch the caller must recheck the physical staging target, the serving origin and current authority. Requalify after changing the binding.

The command checks the image digest, revision, database, login, TLS options and deployment mode before acting. For an exited web container it starts that exact container. For a running web container it proceeds directly to verification. Both paths wait for HTTP health and use the real private sign-in and dashboard journey. SSM invocation `5401b044-512a-4b68-b650-eb0ace658e9b` passed the running-container path on December 19. Its caller was the provisioning session. A dispatched Heimdall response to a real alert and the offline interval require their own receipts.
