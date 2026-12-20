"""Qualify an existing green candidate against a clean control before another full-suite run."""
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from typing import Any, Callable
from xml.etree import ElementTree

BUCKET = "mimir-heimdall-operations-411113550285-us-east-1"
E2E = ["-p", "scripts.operations.bpe09_browser_cache", "-c", "tests/e2e/pytest.ini", "--ds=mimir.settings.e2e"]


def route_failures(cases: list) -> dict[str, list[str]]:
    """Extract comparable local browser route assertions independently of temporary server port."""
    results = {}
    for case in cases:
        failure = case.find("failure")
        module, name = case.get("classname", ""), case.get("name", "")
        if failure is None or not re.fullmatch(r"test_\w+", module) or not re.fullmatch(r"test_\w+", name):
            continue
        loc = r"http://(?:localhost|127\.0\.0\.1):\d+(/[\w./-]*)"
        expected = re.search("Page URL expected to be '" + loc + "'", failure.text or "")
        actual = re.search("Actual value: " + loc + r"(?:\s|$)", failure.text or "")
        if expected and actual:
            results[f"tests/e2e/{module}.py::{name}"] = [expected[1], actual[1]]
    return results


def retained(aws: Any, case: str, build: str, file: str, out: Path) -> bytes:
    """Read the fixed case artifact, retaining its provider version and digest in the new receipt."""
    key = f"engineering/bpe09/{case}/{build.split(':')[-1]}/{file}"
    obj = aws.client("s3").get_object(Bucket=BUCKET, Key=key)
    body = obj["Body"].read()
    with (out / "qualification-inputs.jsonl").open("a") as stream:
        stream.write(json.dumps(dict(key=key, version=obj["VersionId"], sha256=sha256(body).hexdigest()))+"\n")
    return body


def product_patch(raw: bytes, root: Path, frozen: bytes) -> bytes:
    """Bind unchanged regression bytes to the retained combined diff and verify ordinary source paths."""
    sections = [b"diff --git "+p for p in raw.split(b"diff --git ")[1:]]
    product, tests = [], []
    for section in sections:
        header = re.fullmatch(rb"diff --git a/([\w./-]+) b/([\w./-]+)", section.splitlines()[0])
        if not header or header[1] != header[2] or any(p.startswith(b".") for p in header[1].split(b"/")):
            raise ValueError("Unexpected candidate paths")
        path = header[1].decode()
        if path.startswith("tests/"):
            tests.append(section)
        elif path.startswith(("methodology/","mcp_integration/","accounts/","factory/","templates/","static/js/")) and not (root/path).is_symlink() and (root/path).is_file():
            product.append(section)
        else:
            raise ValueError("Unqualified product change")
    if b"".join(tests) != frozen or not product or any(token in raw for token in (b"\nnew file mode ",b"\nold mode ",b"\ndeleted file mode ",b"\nrename ")):
        raise ValueError("Candidate does not preserve the retained regression")
    return b"".join(product)


def qualify(aws: Any, result: dict, root: Path, out: Path, run: Callable, is_red: Callable) -> bool:
    """Recheck an existing repair after a runner revision and isolate baseline product failures."""
    case = result["case"]
    row = aws.resource("dynamodb").Table("mimir-heimdall-event-ledger").get_item(Key={"id":case},ConsistentRead=True)["Item"]
    build = row.get("bpe09_handoff",{}).get("qualification_build")
    if not build:
        return False
    if not re.fullmatch(r"mimir-bpe09-receiver:[0-9a-f-]{36}",build):
        raise ValueError("Unexpected qualification source")
    old = json.loads(retained(aws,case,build,"result.json",out))
    if (old["case"],old["build"],old.get("failure")) != (case,build,"Regression or E2E gate is open") or not old.get("green"):
        raise ValueError("Missing previous candidate evidence")
    changed = subprocess.check_output(["git","diff","--name-only",old["source"],"HEAD"],cwd=root,text=True).splitlines()
    candidate = retained(aws,case,build,"candidate.patch",out)
    paths_in_candidate={x.decode() for x in re.findall(rb"^diff --git a/([\w./-]+) b/",candidate,re.M)}
    if not paths_in_candidate or set(changed).intersection(paths_in_candidate):
        return False
    frozen = retained(aws,case,build,"regression.patch",out)
    patch = product_patch(candidate,root,frozen)
    nodes=old["nodes"]
    paths=[s.decode() for s in re.findall(rb"^diff --git a/(tests/[\w/]+\.py) b/",frozen,re.M)]
    if not nodes or not all(re.fullmatch(r"[\w/:.]+",n) and n.partition("::")[0] in paths for n in nodes):
        raise ValueError("Invalid frozen test references")
    previous = route_failures(ElementTree.fromstring(retained(aws,case,build,"e2e.xml",out)).findall(".//testcase")) if old["ui"] else {}
    probes = sorted(previous)[:6]
    control = route_failures(run("baseline-routes",E2E+probes)[1]) if probes else {}
    result.update(source=subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip(),
                  candidate_source=old["source"],qualified_from=build,nodes=nodes,ui=old["ui"],baseline_routes=control)
    subprocess.run(["git","apply","--check","-"],cwd=root,input=frozen,check=True)
    subprocess.run(["git","apply","-"],cwd=root,input=frozen,check=True)
    code,cases=run("red-retained",nodes)
    if not is_red(code,cases) or len(cases)!=len(nodes):
        raise ValueError("Frozen tests no longer reproduce")
    result["red"]=datetime.now(UTC).isoformat()
    subprocess.run(["git","apply","--check","-"],cwd=root,input=patch,check=True)
    subprocess.run(["git","apply","-"],cwd=root,input=patch,check=True)
    code,cases=run("green-retained",nodes)
    if code or len(cases)!=len(nodes) or any(len(c) for c in cases):
        raise ValueError("Retained candidate no longer passes")
    result["green"]=datetime.now(UTC).isoformat()
    (out/"candidate.patch").write_bytes(candidate)
    (out/"regression.patch").write_bytes(frozen)
    observed=route_failures(run("candidate-routes",E2E+probes)[1]) if probes else {}
    matched={n:v for n,v in observed.items() if previous.get(n)==control.get(n)==v}
    if matched:
        result["preexisting_failures"]=matched
        raise ValueError("Clean base and candidate fail the same independent browser journeys")
    result.update(gap=old.get("gap"),diagnosis=old.get("diagnosis"))
    return True
