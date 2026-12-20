# Starting and reading an isolated POS-05 trial

Use the installed Mimir qualification environment and cloud worker. Confirm a successful private staging deployment and green staging and production observations. The operator or commissioning workload enrolls one trial using its provisioning grant.

```sh
python -m scripts.operations.enroll_pos05 enroll "$INVITATION_FILE"
python -m scripts.operations.send_laptop_pulses "$INVITATION_FILE"
```

Keep the owner-only invitation private. Confirm two AWS acknowledgements at least ten seconds apart before disconnecting. Enrollment lasts one day. The trigger is three minutes of silence after consecutive server-witnessed pulses. The cloud collects a new installed-worker preflight after silence, binds the trial to that pulse version, and waits for both observed grants to expire before releasing the private runner fault. The three-hour exercise window begins at the last witnessed pulse. Keep the laptop offline through that window and record the physical disconnect and reconnect times. A later pulse invalidates admission for that baseline.

The receipt endpoint is read-only and scoped to the invitation. It uses the receipt service's workload role to read the stored version.

```sh
python -m scripts.operations.enroll_pos05 receipt "$INVITATION_FILE"
```

Heimdall can also run its installed CodeBuild task `pos05-receipt` with the trial UUID in `HEIMDALL_EVENT_ID`. It reads S3 as its own service role before requesting a GitHub token. A completed verdict carries the original and replacement credential expirations, recovery, owner delivery and production observations. A waiting or expired receipt does not qualify recovery. Compare the final timestamps with the operator's physical offline interval.
