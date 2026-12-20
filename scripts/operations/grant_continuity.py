"""Renew the Mimir installation grant from AWS while GitHub independently schedules cold starts."""
from datetime import UTC, datetime, timedelta
import json
from typing import Any, Mapping
from urllib.request import HTTPRedirectHandler, Request, build_opener

import boto3

RENEW_AHEAD = timedelta(minutes=30)
SECRET = "/mimir/heimdall/github-installation"


def renewal_state(grant: Mapping[str, Any], now: datetime) -> str:
    """Select the ordinary renewal path using the provider expiration.

    :param grant: Installed repository grant returned by Secrets Manager.
    :param now: Aware UTC time at the cloud scheduler.
    :return: Healthy, renew, or awaiting the independent GitHub issuer.
    :raises ValueError: If the identity, credential or clock is invalid.
    """
    if grant.get("installation_id")!="194942136" or grant.get("repository")!="FeatureFactory-io/mimir":
        raise ValueError("Unexpected GitHub installation")
    if not isinstance(grant.get("token"),str) or not grant["token"]:
        raise ValueError("Missing repository grant")
    expires=datetime.fromisoformat(grant["expires_at"])
    if expires.tzinfo is None or now.tzinfo is None:
        raise ValueError("Grant expiration requires timezone-aware clocks")
    left=expires-now
    if left<=timedelta(seconds=60):
        return "awaiting-issuer"
    return "renew" if left<=RENEW_AHEAD else "healthy"


class FixedEndpoint(HTTPRedirectHandler):
    """Keep the installation credential at the intended provider."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Unexpected redirect during renewal dispatch")


def handler(event: Mapping[str, Any], context: object) -> dict[str,str]:
    """Request early renewal without reading an operator credential.

    :param event: AWS scheduler tick.
    :param context: Lambda invocation context.
    :return: Nonsecret renewal disposition and expiration.
    :raises RuntimeError: When independent GitHub issuance is required or dispatch fails.
    """
    aws=boto3.Session(region_name="us-east-1")
    raw=aws.client("secretsmanager").get_secret_value(SecretId=SECRET)
    grant=json.loads(raw["SecretString"])
    state=renewal_state(grant,datetime.now(UTC))
    receipt={"state":state,"expires":grant["expires_at"],"version":raw["VersionId"]}
    print(json.dumps(receipt),flush=True)
    if state=="awaiting-issuer":
        raise RuntimeError("No usable installation grant; awaiting independent GitHub issuance")
    if state=="renew":
        request=Request("https://api.github.com/repos/FeatureFactory-io/mimir/dispatches",
            data=b'{"event_type":"mimir-refresh-workload-grant"}',method="POST",
            headers={"Authorization":"Bearer "+grant["token"],"Content-Type":"application/json"})
        with build_opener(FixedEndpoint).open(request,timeout=10) as response:
            if response.status!=204:
                raise RuntimeError("Early renewal request was not acknowledged")
    return receipt
