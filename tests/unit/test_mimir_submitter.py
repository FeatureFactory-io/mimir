"""Only the dedicated nonstaff operations actor may receive the service login."""
import pytest

from scripts.operations.mimir_submitter import bind_submitter


@pytest.mark.django_db
def test_bind_submitter_with_new_secret_creates_one_nonstaff_account_on_replay(django_user_model):
    grant = {"username":"heimdall-cloud-operations","password":"a" * 64}
    user_id = bind_submitter(grant)
    assert bind_submitter(grant) == user_id
    actor = django_user_model.objects.get(pk=user_id)
    assert actor.check_password(grant["password"])
    assert actor.is_active and not actor.is_staff and not actor.is_superuser


@pytest.mark.django_db
def test_bind_submitter_with_preexisting_different_identity_preserves_account(django_user_model):
    actor = django_user_model.objects.create_user("heimdall-cloud-operations", password="existing")
    with pytest.raises(ValueError):
        bind_submitter({"username":actor.username,"password":"b" * 64})
    actor.refresh_from_db()
    assert actor.check_password("existing")


@pytest.mark.parametrize("grant", [{"username":"someone-else","password":"z" * 64},
                                  {"username":"heimdall-cloud-operations","password":"too-short"}])
def test_bind_submitter_with_incorrect_grant_refuses_before_database_access(grant):
    with pytest.raises(ValueError):
        bind_submitter(grant)
