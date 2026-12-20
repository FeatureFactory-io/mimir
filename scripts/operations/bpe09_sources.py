"""Provide exact, read-only source lookups and restore verified test-only checkpoints."""

import ast
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from typing import Any


def excerpt(root: Path, path: str, symbols: list[str]) -> str:
    """Read exact tracked definitions without granting the model a shell or credentials."""
    if (
        not path.endswith(".py")
        or not path.startswith(
            (
                "methodology/",
                "mcp_integration/",
                "accounts/",
                "factory/",
                "tests/",
                "mimir/",
            )
        )
        or ".." in Path(path).parts
        or (root / path).is_symlink()
    ):
        raise ValueError("Expected an ordinary project source file")
    subprocess.run(
        ["git", "ls-files", "--error-unmatch", "--", path],
        cwd=root,
        stdout=subprocess.DEVNULL,
        check=True,
    )
    source = (root / path).read_text()
    if not symbols:
        return source[:24000]
    lines = source.splitlines(keepends=True)
    chosen = [
        n
        for n in ast.walk(ast.parse(source))
        if getattr(n, "name", None) in symbols and hasattr(n, "end_lineno")
    ]
    return "\n".join("".join(lines[n.lineno - 1 : n.end_lineno]) for n in chosen)[
        :48000
    ]


def restore_red(aws: Any, case: str, root: Path, out: Path) -> dict | None:
    """Restore a provider-versioned test-only patch and original nodes for this exact case."""
    row = (
        aws.resource("dynamodb")
        .Table("mimir-heimdall-event-ledger")
        .get_item(Key={"id": case}, ConsistentRead=True)
        .get("Item", {})
    )
    ref = row.get("bpe09_handoff", {}).get("resume_red")
    if not ref:
        return None
    build = ref["build"]
    if not re.fullmatch(r"mimir-bpe09-receiver:[0-9a-f-]{36}", build):
        raise ValueError("Invalid prior receiver ID")
    bucket = "mimir-heimdall-operations-411113550285-us-east-1"
    key = f"engineering/bpe09/{case}/{build.split(':')[-1]}/"

    def read(name, version):
        return (
            aws.client("s3")
            .get_object(Bucket=bucket, Key=key + name, VersionId=version)["Body"]
            .read()
        )

    old = json.loads(read("result.json", ref["result_version"]))
    patch = read("regression.patch", ref["patch_version"])
    if (
        old["case"] != case
        or old["build"] != build
        or not old.get("red")
        or sha256(patch).hexdigest() != ref["digest"]
    ):
        raise ValueError("Checkpoint does not match original failing run")
    headers = re.findall(rb"^diff --git a/(\S+) b/(\S+)$", patch, re.M)
    if not headers or any(
        a != b or not re.fullmatch(rb"tests/(?:\w+/)*test_\w+\.py", a)
        for a, b in headers
    ):
        raise ValueError("Checkpoint must contain only regular regression test edits")
    if re.search(
        rb"^(?:old mode|new mode|new file mode|deleted file mode|rename|GIT binary patch)",
        patch,
        re.M,
    ):
        raise ValueError("Invalid regression patch modes")
    subprocess.run(["git", "apply", "--check", "-"], cwd=root, input=patch, check=True)
    subprocess.run(["git", "apply", "-"], cwd=root, input=patch, check=True)
    (out / "regression.patch").write_bytes(patch)
    return old


def select_reads(requests: list, inventory: list[str]) -> dict[str, list[str]]:
    """Select a bounded set of tracked files from an advisory source discovery response."""
    if not isinstance(requests, list):
        raise ValueError("Source discovery requires a list")
    selected = {}
    for request in requests:
        path = request.get("path") if isinstance(request, dict) else request
        if not isinstance(path, str) or path not in inventory or path in selected:
            continue
        symbols = request.get("symbols", []) if isinstance(request, dict) else []
        selected[path] = [s for s in symbols if isinstance(s, str)] if isinstance(symbols, list) else []
        if len(selected) == 16:
            break
    return selected
