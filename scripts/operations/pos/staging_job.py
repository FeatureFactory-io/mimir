"""Exercise the deployed Galdr thread inside an isolated staging image with a disposable SQLite DB."""

import json
import os
import time
from pathlib import Path


def exercise() -> dict:
    from django.conf import settings
    from django.contrib.auth import get_user_model
    from django.core.management import call_command
    from django.test import override_settings

    from methodology.models import PipChange, Playbook
    from methodology.services.pip_service import PIPService

    db = settings.DATABASES["default"]
    if (
        db["ENGINE"] != "django.db.backends.sqlite3"
        or str(db["NAME"]) != "/tmp/qualification.sqlite3"
    ):
        raise ValueError("Requires disposable qualification database")
    call_command("migrate", verbosity=0, interactive=False)
    actor = get_user_model().objects.create_user(username="pos-qualification")
    book = Playbook.objects.create(
        name="POS staging qualification",
        category="development",
        author=actor,
        status="released",
        version="1.0",
    )
    proposal = PIPService.create_draft_for_playbook(
        actor=actor,
        playbook_id=book.pk,
        title="POS staging worker qualification",
        summary="Verify asynchronous completion",
    )
    PIPService.add_change(
        actor=actor,
        pip=proposal,
        change_type=PipChange.CHANGE_ADD,
        entity_type=PipChange.ENTITY_SKILL,
        name="Observe host capacity",
        content="Read available bytes.",
    )
    with override_settings(GALDR_EAGER=False):
        start = time.monotonic()
        PIPService.submit_for_review(actor=actor, pip=proposal)
        observed = set()
        while time.monotonic() - start < 30:
            for thread in Path("/proc/self/task").glob("*/comm"):
                try:
                    if thread.read_text().startswith("galdr-pip-"):
                        observed.add(thread.read_text().strip())
                except FileNotFoundError:
                    pass
            proposal.refresh_from_db()
            if proposal.reviewed_at and proposal.status == "reviewed":
                return {
                    "label": proposal.title,
                    "status": proposal.status,
                    "reviewed": proposal.reviewed_at.isoformat(),
                    "threads": sorted(observed),
                    "elapsed": round(time.monotonic() - start, 3),
                    "db": "disposable SQLite",
                    "provider": "stub",
                }
            time.sleep(0.005)
    raise RuntimeError("Worker did not finish")


if __name__ == "__main__":
    import django

    os.environ.update(
        DJANGO_SETTINGS_MODULE="mimir.settings.test",
        DATABASE_URL="sqlite:////tmp/qualification.sqlite3",
    )
    django.setup()
    print(json.dumps(exercise()))
