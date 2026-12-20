"""Publish a reviewed repair through the ordinary release workflow under a case-specific grant."""
from datetime import datetime,UTC
import re
from typing import Any

from .bug_integration import git
from .github_bugs import REPO, api, pages


def approved_tag(grant: dict, number: int, now: float) -> str:
    """Bind a time-limited delivery authorization to one canonical issue and semantic release tag."""
    if grant.get("issue") != number or grant.get("owner") != "release-operator":
        raise ValueError("Release grant does not match the original issue")
    tag=grant.get("tag","")
    if not re.fullmatch(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)",tag):
        raise ValueError("Unexpected release tag")
    expires=datetime.fromisoformat(grant["expires"])
    if expires.tzinfo is None or expires.timestamp()<=now:
        raise ValueError("Release authorization expired")
    return tag


def publish_release(grant: dict, issue: int, merged: str, pull: str) -> dict:
    """Create or resume an immutable GitHub release at the reviewed merge, triggering ordinary CI."""
    tag=approved_tag(grant,issue,datetime.now(UTC).timestamp())
    if not re.fullmatch(r"[a-f0-9]{40}",merged):
        raise ValueError("Invalid reviewed merge")
    ref="refs/tags/"+tag
    if not git("ls-remote","origin",ref):
        api(REPO+"/git/refs","-X","POST","-f","ref="+ref,"-f","sha="+merged)
    if git("ls-remote","origin",ref).split()!=[merged,ref]:
        raise ValueError("Release tag already belongs to a different commit")
    releases=[r for r in pages(REPO+"/releases?per_page=100") if r["tag_name"]==tag]
    if not releases:
        release=api(REPO+"/releases","-X","POST","-f","tag_name="+tag,
                    "-f","target_commitish="+merged,"-f","name="+tag,
                    "-f","body="+f"Refs #{issue}. Reviewed repair {pull}.", "-F","draft=false","-F","prerelease=false")
    else:
        release,=releases
    if release["draft"] or release["prerelease"] or release["tag_name"]!=tag or not release.get("published_at"):
        raise ValueError("Expected a published release for the reviewed commit")
    return dict(tag=tag,url=release["html_url"],at=release["published_at"],source=merged)
