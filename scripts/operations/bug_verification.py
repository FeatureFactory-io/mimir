"""Verify a source-bound application edit against project-owned acceptance examples."""

import ast
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile
from typing import Any

REGISTRY = Path(__file__).parent / "acceptance"
# Calls available to pure text transformation bodies in the enrolled search formatter.
NAMES = {"escape", "mark_safe", "str", "len", "enumerate", "list", "tuple"}
METHODS = {
    "finditer",
    "escape",
    "compile",
    "group",
    "start",
    "end",
    "span",
    "append",
    "join",
    "strip",
    "lower",
    "casefold",
    "split",
    "sub",
    "search",
    "extend",
}
ATTRIBUTES = METHODS | {"IGNORECASE", "I"}
RUNNER = """import importlib,json,sys
fn=getattr(importlib.import_module(sys.argv[1]),sys.argv[2])
print(json.dumps([str(fn(*args)) for args in json.load(sys.stdin)]))"""


def checked_edit(
    source: str, candidate: dict, function: str = "highlight_search_term"
) -> str:
    """Validate the candidate against the base and restrict changes to a pure function body."""
    edit = candidate["proposal"]
    if (
        sha256(source.encode()).hexdigest() != candidate["base"]
        or source.count(edit["before"]) != 1
    ):
        raise ValueError("Candidate base or replacement context changed")
    updated = source.replace(edit["before"], edit["after"], 1)
    if updated == source:
        raise ValueError("Empty candidate")
    old, new = ast.parse(source), ast.parse(updated)
    fns = [
        [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == function]
        for tree in (old, new)
    ]
    if any(len(fs) != 1 for fs in fns):
        raise ValueError("Unenrolled function")
    original, proposed = fns[0][0], fns[1][0]
    for stmt in proposed.body:
        for n in ast.walk(stmt):
            if isinstance(
                n,
                (
                    ast.Import,
                    ast.ImportFrom,
                    ast.Global,
                    ast.Nonlocal,
                    ast.ClassDef,
                    ast.FunctionDef,
                    ast.AsyncFunctionDef,
                    ast.While,
                    ast.Delete,
                    ast.With,
                    ast.Try,
                    ast.Raise,
                ),
            ):
                raise ValueError("Change exceeds formatter authority")
            if isinstance(n, ast.Attribute) and (
                n.attr not in ATTRIBUTES or not isinstance(n.ctx, ast.Load)
            ):
                raise ValueError("Unapproved attribute")
            if isinstance(n, ast.Call) and not (
                (isinstance(n.func, ast.Name) and n.func.id in NAMES)
                or (isinstance(n.func, ast.Attribute) and n.func.attr in METHODS)
            ):
                raise ValueError("Unapproved call")
            if isinstance(n, ast.Name) and n.id.startswith("__"):
                raise ValueError("Unapproved binding")
    proposed.body = original.body
    if ast.dump(old) != ast.dump(new):
        raise ValueError("Candidate changed the public contract or module")
    return updated


def contract_for(path: str) -> dict | None:
    """Resolve the verification contract exclusively from the installed revision."""
    matches = [
        c
        for f in REGISTRY.glob("*.json")
        if (c := json.loads(f.read_text()))["module"] == path
    ]
    if len(matches) > 1:
        raise ValueError("Ambiguous acceptance contract")
    return matches[0] if matches else None


def isolated(image: str, root: Path, args: list[str], inputs: str = "") -> str:
    """Run trusted test entry points with no credentials, network, writable checkout or host privileges."""
    cmd = [
        "docker",
        "run",
        "--rm",
        "--network=none",
        "--read-only",
        "--user=65534:65534",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=64",
        "--memory=512m",
        "--cpus=1",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,size=64m",
        "--mount",
        f"type=bind,source={root},target=/project,readonly",
        "-w",
        "/project",
        "-e",
        "PYTHONDONTWRITEBYTECODE=1",
        "-e",
        "PYTHONPATH=/project",
        "--entrypoint",
        "python",
        "-i",
        image,
        *args,
    ]
    run = subprocess.run(
        cmd, input=inputs, text=True, capture_output=True, timeout=60, check=True
    )
    return run.stdout


def verify(image: str, root: Path, contract: dict, expected_pass: bool) -> dict:
    """Compare separately computed outputs with the trusted oracle and run the existing unit suite."""
    examples = contract["examples"]
    args = [
        "-c",
        RUNNER,
        contract["module"].removesuffix(".py").replace("/", "."),
        contract["function"],
    ]
    observed = json.loads(
        isolated(image, root, args, json.dumps([r[:-1] for r in examples]))
    )
    if not isinstance(observed, list) or len(observed) != len(examples):
        raise ValueError("Invalid test output")
    mismatched = [i for i, (r, v) in enumerate(zip(examples, observed)) if r[-1] != v]
    if bool(mismatched) == expected_pass:
        raise ValueError(
            f"Unexpected regression outcome: mismatched examples {mismatched}"
        )
    if expected_pass:
        output = isolated(
            image,
            root,
            [
                "-m",
                "pytest",
                "--noconftest",
                "-c",
                "/dev/null",
                "-p",
                "no:cacheprovider",
                "-q",
                contract["suite"],
            ],
        )
        import re

        results = re.findall(r"(?:^|\s)([1-9][0-9]*) passed(?:,| in )", output)
        if len(results) != 1:
            raise ValueError("Missing original suite result")
        count = int(results[0])
    else:
        count = 0
    return dict(examples=len(examples), mismatched=mismatched, existing_tests=count)
