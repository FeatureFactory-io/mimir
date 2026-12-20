"""Let the engineering model inspect and edit a private project copy without provider credentials."""
from pathlib import Path
import re
import subprocess
from typing import Callable
from uuid import uuid4

PRODUCT = ("methodology/", "accounts/", "mcp_integration/", "factory/", "templates/", "static/js/")
MAX_TURNS = 28


def export_paths(paths: list[str], tracked: set[str]) -> list[str]:
    """Allow only existing ordinary product files to cross into independent verification."""
    if not paths or len(paths) > 30 or any(
        path not in tracked or not path.startswith(PRODUCT)
        or not re.fullmatch(r"[\w./-]+", path) or any(p.startswith(".") for p in Path(path).parts)
        or "/migrations/" in path or not path.endswith((".py", ".html", ".js"))
        for path in paths
    ):
        raise ValueError("Invalid product file list")
    return list(dict.fromkeys(paths))


def docker(*args: str, timeout: int = 90, check: bool = True) -> subprocess.CompletedProcess:
    """Run Docker with arguments supplied directly, without host shell interpretation."""
    return subprocess.run(["docker", *args], capture_output=True, timeout=timeout, check=check)


def collect(name: str, root: Path, paths: list[str], tracked: set[str]) -> dict[str, bytes]:
    """Read explicit regular file contents and validate every export before updating the host."""
    changes = {}
    for path in export_paths(paths, tracked):
        dest = root / path
        if dest.is_symlink() or not dest.is_file() or not dest.resolve().is_relative_to(root):
            raise ValueError("Invalid original source file")
        result = docker("exec", "-w", "/tmp/project", name, "sh", "-ceu",
            'test -f "$1" && test ! -L "$1" && test "$(wc -c < "$1")" -le 1000000 && cat -- "$1"',
            "read-source", path)
        if dest.read_bytes() != result.stdout:
            changes[path] = result.stdout
    if not changes:
        raise ValueError("The workspace did not produce a product change")
    return changes


def engineering_session(name: str, root: Path, context: dict, nodes: list[str], model: Callable, verify: Callable) -> str:
    """Keep observed tool results in context and evaluate completion against independent frozen tests."""
    tracked = set(subprocess.check_output(["git", "ls-files"], cwd=root, text=True).splitlines())
    history = []
    instruction = (
        "You are Dr Dobbs operating a disposable Linux checkout. Use the shell inside it to inspect and "
        "implement this ordinary bug. You can read full files and use Python heredocs to edit them. "
        "Reply with JSON {command:string} to run a shell command, or {files:[exact changed product paths],"
        "diagnosis:string} to submit the result to independent testing. Gather context before editing. "
        "Only named tracked ordinary product files are exported. The failing tests are frozen. Preserve auth. "
        "A shell command starts in the project root; edits persist across turns. No external network. "
        "You can run the named pytest tests in this checkout. React to actual output, including failures."
    )
    for turn in range(MAX_TURNS):
        response = model(instruction, context | {"frozen_tests": nodes, "history": history})
        if "command" in response:
            cmd = response["command"]
            if not isinstance(cmd, str) or not 0 < len(cmd) <= 40000:
                raise ValueError("Invalid workspace command")
            run = docker("exec", "-w", "/tmp/project", name, "sh", "-c", cmd, check=False, timeout=240)
            evidence = (run.stdout + run.stderr).decode(errors="replace")
            history.append(dict(command=cmd, exit=run.returncode, output=evidence[:9000]+(evidence[-4000:] if len(evidence)>9000 else "")))
        else:
            changes = collect(name, root, response.get("files", []), tracked)
            for path, body in changes.items():
                (root/path).write_bytes(body)
            passed, details = verify(turn)
            if passed:
                return str(response["diagnosis"])
            for path in changes:
                subprocess.run(["git", "restore", "--", path], cwd=root, check=True)
            history.append(dict(submission=response, independent_test_result=details))
        print(f"Workspace turn {turn + 1} completed", flush=True)
    raise ValueError("Engineering workspace reached its turn limit without passing the frozen tests")


def implement(root: Path, context: dict, nodes: list[str], model: Callable, verify: Callable) -> str:
    """Create an isolated, unprivileged project workspace with no cloud or publication credentials."""
    name = "bpe09-" + uuid4().hex
    docker("run", "-d", "--name", name, "--network=none", "--cap-drop=ALL",
           "--security-opt=no-new-privileges", "--user=1000:1000", "--pids-limit=512", "--memory=4g",
           "-e", "HOME=/tmp/home", "-e", "MIMIR_ENV=test", "-e", "DJANGO_SETTINGS_MODULE=mimir.settings.test",
           "-v", f"{root}:/input:ro", "-w", "/tmp", "bpe09-tests", "sleep", "7200")
    try:
        docker("exec", name, "sh", "-ceu", "mkdir /tmp/project /tmp/home; cp -R /input/. /tmp/project/")
        # Shell sessions start in the actual project, regardless of image or service defaults.
        return engineering_session(name, root, context, nodes, model, verify)
    finally:
        docker("rm", "-f", name, check=False)
