# Starting the laptop witness for POS-05

First qualify the application and cloud incident paths in the operations contract. Use a new successful staging-preflight build of the installed Heimdall worker. In the repository environment with boto3 installed, check the live CodeBuild, CloudWatch, CloudFormation and S3 records.

```sh
python -m scripts.operations.prepare_pos05 "$PREFLIGHT_BUILD_UUID"
```

At the approved offline drill, create the invitation on the laptop and start the pulse sender. The arming step creates the file exclusively with owner-only permissions. Its parent directory must already exist. Keep this file private. The activation checks the previously observed S3 ETag to prevent overlapping trials. After an ambiguous activation response, inspect the cloud trial ID before retrying.

```sh
python -m scripts.operations.prepare_pos05 "$PREFLIGHT_BUILD_UUID" --arm "$INVITATION_FILE"
python -m scripts.operations.send_laptop_pulses "$INVITATION_FILE"
```

Check that the cloud received two consecutive pulse versions at least ten seconds apart and both workload grants are still valid. Keep the sender running and disconnect the laptop when instructed. Keep it offline through the agreed observation window. Record the actual disconnection and reconnection times when collecting the provider evidence. The sender alone cannot attest to a physical disconnection.
