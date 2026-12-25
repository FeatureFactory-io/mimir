# Full-suite verification by Heimdall

`mimir-bpe09-receiver` runs the whole suite (`tests/`) and the browser suite (`tests/e2e/`)
in its own disposable container. Every repair must pass both before integration.

To prove one commit without repairing anything, for example before a release:

```bash
aws codebuild start-build --project-name mimir-bpe09-receiver --environment-variables-override name=HEIMDALL_VERIFY_REVISION,value=<full commit SHA>,type=PLAINTEXT
```

The receipt and JUnit reports are stored under `engineering/bpe09/verification/<build>/`
in the operations bucket. `state` is `verified` only when both suites pass.

The controller code and test image come from the stack's `SourceRevision`. Update
`MimirBpe09Receiver` when `requirements*.txt` or the receiver changes.
