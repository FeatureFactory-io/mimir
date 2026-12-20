"""Record ongoing laptop presence; network loss never becomes a successful local exit."""
import argparse
from datetime import UTC, datetime
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID


class FixedDestination(HTTPRedirectHandler):
    """Never forward the trial capability to another URL."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Unexpected witness endpoint redirect")


def send(config: dict, directory: Path) -> None:
    """Send sequential pulses until the bounded deadline, retrying any ambiguous delivery.

    :param config: In-memory trial invitation loaded from a mode-0600 file.
    :param directory: Local directory for the nonsecret acknowledged sequence.
    :raises ValueError: If the endpoint, trial or deadline does not match the invitation.
    """
    trial=str(UUID(config["trial"]))
    if not re.fullmatch(r"https://[a-z0-9]+\.execute-api\.us-east-1\.amazonaws\.com",config["endpoint"]):
        raise ValueError("Unexpected cloud witness endpoint")
    target=f"{config['endpoint']}/trials/{trial}/pulse"
    state=directory/(trial+".sequence")
    seq=int(state.read_text())+1 if state.exists() else 1
    client=build_opener(FixedDestination)
    while datetime.now(UTC)<datetime.fromisoformat(config["deadline"]):
        request=Request(target,data=json.dumps({"sequence":seq}).encode(),method="POST",
                        headers={"Content-Type":"application/json","Authorization":"Bearer "+config["token"]})
        try:
            with client.open(request,timeout=6) as reply:
                if reply.status!=204:raise ValueError("Cloud witness did not acknowledge the pulse")
            tmp=state.with_suffix(".next")
            tmp.write_text(str(seq));tmp.replace(state)
            print(f"Cloud acknowledged pulse {seq}",flush=True)
            seq+=1
        except (HTTPError,URLError,TimeoutError) as exc:
            print("Cloud pulse unconfirmed",getattr(exc,"code",type(exc).__name__),flush=True)
        time.sleep(15)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("invitation",type=Path)
    invitation=parser.parse_args().invitation
    if invitation.stat().st_mode & 0o077:raise ValueError("Restrict the trial invitation to its owner")
    send(json.loads(invitation.read_bytes()),invitation.parent)
