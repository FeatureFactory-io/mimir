from django.urls import path
from . import views
from . import experts_views
from . import playbook_how_to_use_views as how_to_use_views
from . import playbooks_views

urlpatterns = [
    path("playbooks/how-to-use/", how_to_use_views.how_to_use_guest, name="mockup_playbook_how_to_use_guest"),
    path("playbooks/how-to-use/member/", how_to_use_views.how_to_use_member, name="mockup_playbook_how_to_use_member"),
    path("playbooks/how-to-use/collapsed/", how_to_use_views.how_to_use_collapsed, name="mockup_playbook_how_to_use_collapsed"),
    path('experts/', experts_views.experts_list, name='mockup_experts_list'),
    path('experts/profile/', experts_views.expert_own_profile, name='mockup_experts_own_profile'),
    path('experts/playbooks/<int:pk>/', experts_views.expert_playbook, name='mockup_experts_playbook'),
    path('experts/<str:username>/', experts_views.expert_detail, name='mockup_expert_detail'),
    path("playbooks/", playbooks_views.playbooks_list, name="mockup_playbooks_list"),
    path("", views.mockup_index, name="mockup_index"),
    # ── Use cases (public landing) ────────────────────────────────────────
    path("use-cases/", views.use_cases, name="mockup_use_cases"),
    # ── Auth flow ──────────────────────────────────────────────────────────
    path("auth/register/", views.auth_register, name="mockup_auth_register"),
    path("auth/login/", views.auth_login, name="mockup_auth_login"),
    # ── Profile ───────────────────────────────────────────────────────────
    path("profile/", views.profile_view, name="mockup_profile"),
    path("profile/edit/", views.profile_edit, name="mockup_profile_edit"),
    # ── PIPs ──────────────────────────────────────────────────────────────
    path("pips/", views.pip_list, name="mockup_pip_list"),
    path("pips/create/", views.pip_create, name="mockup_pip_create"),
    path("pips/<int:pip_id>/", views.pip_detail, name="mockup_pip_detail"),
    path("pips/<int:pip_id>/admin-review/", views.pip_admin_review, name="mockup_pip_admin_review"),
    # ── Teams ─────────────────────────────────────────────────────────────
    path("teams/", views.teams_browse, name="mockup_teams_browse"),
    path("teams/create/", views.teams_create, name="mockup_teams_create"),
    path("teams/<int:team_id>/", views.teams_detail, name="mockup_teams_detail"),
    path("teams/<int:team_id>/manage/", views.teams_manage, name="mockup_teams_manage"),
    # ── Global search (NAV-06 mockup) ───────────────────────────────────────
    path("search/", views.search_results, name="mockup_search_results"),
    path("search/suggestions/", views.search_suggestions, name="mockup_search_suggestions"),
    # ── Copy Prompt (Act 17 mockup) ─────────────────────────────────────────
    path("copy-prompt/", views.copy_prompt_index, name="mockup_copy_prompt_index"),
    path(
        "copy-prompt/activities/",
        views.copy_prompt_activity_list,
        name="mockup_copy_prompt_activity_list",
    ),
    path(
        "copy-prompt/activities/empty/",
        views.copy_prompt_activity_list_empty,
        name="mockup_copy_prompt_activity_list_empty",
    ),
    path(
        "copy-prompt/activities/1/",
        views.copy_prompt_activity_detail,
        name="mockup_copy_prompt_activity_detail",
    ),
    path(
        "copy-prompt/activities/1/guest/",
        views.copy_prompt_activity_detail_guest,
        name="mockup_copy_prompt_activity_detail_guest",
    ),
    path(
        "copy-prompt/activities/1/embed/",
        views.copy_prompt_activity_embed,
        name="mockup_copy_prompt_activity_embed",
    ),
    path(
        "copy-prompt/activities/1/error/",
        views.copy_prompt_activity_detail_error,
        name="mockup_copy_prompt_activity_detail_error",
    ),
    # ── Realm top nav + in-app sidebar (FOB-REALM-NAV-SIDEBAR) ──────────────
    path("nav/", views.nav_dashboard, name="mockup_nav_dashboard"),
    path("nav/playbooks/", views.nav_playbooks, name="mockup_nav_playbooks"),
    path("nav/guest/", views.nav_guest, name="mockup_nav_guest"),
    path("nav/mobile/", views.nav_mobile, name="mockup_nav_mobile"),
]
