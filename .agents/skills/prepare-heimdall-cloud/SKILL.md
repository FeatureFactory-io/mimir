---
name: prepare-heimdall-cloud
description: Provision and qualify a Codex Cloud environment for Heimdall-delegated bug repair and AWS operations. Use during POS setup and when OAN dispatches a child into a new or changed environment.
---

# Prepare a Codex cloud worker for Heimdall

Heimdall owns preparation, qualification, repair and takeover. Start by asking “What do I need to be successful in ops for this application?” Walk a real bug from report to verified recovery. Include the commands needed to inspect the serving revision and logs, acknowledge the original issue, reproduce and fix the defect, test against PostgreSQL, submit the patch, follow its authorized rollout and verify the affected journey. For each step identify the executor (parent or cloud child), the tools, service identity, target and observable success. Fill missing tools or bindings and rerun failed steps. When another administrator must grant a permission, Heimdall owns obtaining it and verifying the result.

Open the Operations Contract and choose a representative bug. Record its repository, permitted Git refs, test database, AWS account, region, role, GitHub App installation, and approved read and write operations. Give the child a task ID, environment revision, qualified identity references, issue and acceptance check. A checkout, parent login or healthy watcher does not establish the child’s permissions.

## Install the project toolchain

In Codex Cloud create or edit a named environment for the repository. Put repeatable installation commands in the Install script and service startup and identity checks in the Start skill. Make the skill available in the checked-out repository under `.agents/skills/`. Pin the runtime and service majors from the target revision’s CI. Install Git, GitHub CLI, AWS CLI v2, PostgreSQL clients (including psql, pg_dump and pg_restore), the project’s Python and Django management commands. Include only additional tools the repair path uses. For Mimir the CI baseline is Python 3.14, PostgreSQL 16, ripgrep, Graphviz and both Python requirements files. Add Playwright with the project’s browser and system dependencies for browser journeys.

On Ubuntu with the project Python selected, approved package sources configured and PostgreSQL 16 packages available, the Mimir install step is:

```bash
set -euo pipefail
sudo apt-get update
sudo apt-get install -y git gh postgresql-16 postgresql-client-16 ripgrep graphviz
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-facade.txt pytest-cov pytest-html
.venv/bin/python -m django --version
gh --version
aws --version | grep -F 'aws-cli/2.'
```

Select an environment image with AWS CLI v2, or install the official architecture-matched AWS CLI v2 distribution and verify the vendor signature before installation. Install missing system packages during environment preparation. Use explicit virtualenv paths during tasks because setup-shell activation does not carry over. Allow the required package hosts during installation and the GitHub API, Git transport, identity broker and named regional AWS endpoints during execution.

## Provision the GitHub and AWS grants

1. In the GitHub organization, create or select the Heimdall GitHub App. For a worker that acknowledges issues, pushes fixes, opens PRs and inspects checks, configure repository permissions for Metadata (read), Issues (write), Contents (write), Pull requests (write), Actions (read) and Checks (read). Install it on the named repository, have its owner approve any permission update, and record installation ID, bot login and repository ID. Preserve branch and environment protections.
2. For private runner enrollment, provision a **separate** controller identity with organization Self-hosted runners (write) and repository selection read access as required by the chosen endpoints. Store its signing material separately from the bug-repair identity. Bind the controller to the approved restricted group, repository and protected workflows. Give the repair worker only the contracted invocation of that controller if recovery is assigned.
3. In the AWS account, create or select the provisioning-owned IAM OIDC provider using the issuer and audience displayed for this cloud environment. Create a workload role with web-identity trust limited to that provider, audience and subject. Attach only the operations in the contract. For example, telemetry uses CloudWatch read actions; a staging canary can use PutObject/GetObject/DeleteObject under a dedicated S3 prefix; fixed worker recovery uses the named SSM document and target. Record the account, role ARN, region, resource IDs and expected denials. Keep IAM administration with the provisioning owner.
4. Attach the workload connection in the cloud environment. Configure the GitHub token issuer described below, grant invocation to the intended role, and set the nonsecret binding variables. Verify the GitHub API, repository Git transport, broker, AWS STS and the approved service endpoints are reachable during the agent phase.
5. Start a new child without a developer home or personal CLI sessions. From that child run the database, GitHub and AWS qualification cases below. Record each failed action separately with the provisioning owner responsible for fixing it.

## Bind short-lived credentials to the child

* **AWS.** In the cloud environment’s Advanced OIDC settings attach an AWS connection. Have the provisioning owner configure IAM trust using the displayed issuer, audience and environment subject. Bind the specific role and resources from the contract. Select that connection for the child and set its region. For a self-hosted Codex runtime use its equivalent workload identity, such as an ECS task role. Use the SDK/CLI renewable credential chain. From the child, run `aws sts get-caller-identity` and match the account and assumed role. Then exercise the actual permitted AWS operation against its qualification target.
* **GitHub.** Install a dedicated GitHub App on the selected repository. Bind a trusted token issuer to the child’s workload identity. Have it mint an installation token limited to the repository and assigned operations, then supply it as `GH_TOKEN` to the child command. The issuer retains the signing authority. Record the installation ID, requested grants, expiry and audit actor, and renew the token before expiry. For Git writes configure the credential helper using `gh auth setup-git` in the disposable task home and make a current token available to both Git and gh. Typical bug repair needs issue acknowledgement, branch push, draft PR and checks readback. Keep organization runner enrollment in its own qualified recovery operation. Do not give ordinary repair children organization administration.
* **Task boundary.** Use a fresh task home with operator logins excluded. Keep credentials out of prompts, Git remotes, source, logs and published filesystem snapshots. Where an environment only exposes secrets during setup, use a supported runtime workload exchange or dispatch the privileged step to a qualified runtime. Do not persist setup secrets into a shared cache. If the broker, network or connection is missing, identify the exact grant or endpoint and its owner; keep independent local repair work running.

### Use the GitHub App from the task shell

One supported implementation is an IAM-authenticated Lambda token issuer. The provisioning owner installs the App, stores its private key in a secret readable only by the issuer, and grants the child role invocation on the named function alias. The issuer maps the authenticated role to a server-configured installation, repository ID and maximum permissions; use a dedicated alias and role mapping per grant. Reject other repositories. Sign the App JWT in the issuer, request a short-lived installation token from GitHub for that repository and permission set, and return JSON with `installation_id`, `repository`, `expires_at`, and `token`. Disable response-body logging and tracing of credentials. Never trust caller-supplied grants. Other brokers can implement the same exchange.

Configure the nonsecret variables `HEIMDALL_GH_REPOSITORY`, `HEIMDALL_GH_INSTALLATION_ID`, and `HEIMDALL_GH_BROKER_ARN` in the environment. For the Lambda implementation use the bundled [with-github-app](scripts/with-github-app) with the project virtualenv (boto3 required):

```bash
broker=.agents/skills/prepare-heimdall-cloud/scripts/with-github-app
.venv/bin/python "$broker" gh api "repos/$HEIMDALL_GH_REPOSITORY" --jq .full_name
.venv/bin/python "$broker" gh auth setup-git --hostname github.com
# Use the same wrapper for gh issue, git push and gh pr operations.
```

Each invocation obtains a fresh grant. Keep the environment’s task home and Git helper configuration isolated from developer accounts. Verify the actual GitHub App bot author on the qualification fixture.

## Start an isolated PostgreSQL service

Use a task-owned disposable PostgreSQL instance. On a Linux cloud worker running as a non-root workspace user, this starts a fresh local test cluster. Run once per new task; keep its private directory and reuse the same cluster for subsequent commands in that task. Configure the test environment in each test shell. Use CI’s project test settings if they differ.

```bash
set -euo pipefail
umask 077
pgbin=/usr/lib/postgresql/16/bin
task_pg=$(mktemp -d /tmp/heimdall-pg.XXXXXXXX)
mkdir "$task_pg/socket"
"$pgbin/initdb" -D "$task_pg/data" -U heimdall_test --auth-local=trust --auth-host=reject >/dev/null
"$pgbin/pg_ctl" -D "$task_pg/data" -l "$task_pg/postgres.log" \
  -o "-k $task_pg/socket -c listen_addresses=''" -w start
export PGHOST="$task_pg/socket" PGUSER=heimdall_test PGDATABASE=mimir_test
"$pgbin/createdb" "$PGDATABASE"
export MIMIR_ENV=test DJANGO_SETTINGS_MODULE=mimir.settings
export DATABASE_URL="postgresql://heimdall_test@/mimir_test?host=$PGHOST"
"$pgbin/psql" -X -v ON_ERROR_STOP=1 -c 'select current_database(), current_user'
.venv/bin/python manage.py check
.venv/bin/python manage.py shell -c 'import os; from django.db import connection; c=connection.cursor(); c.execute("select current_database(), current_user, current_setting(%s)", ["unix_socket_directories"]); assert c.fetchone() == (os.environ["PGDATABASE"], os.environ["PGUSER"], os.environ["PGHOST"])'
.venv/bin/python manage.py migrate --noinput
```

Check the effective Django connection with a query through Django as well as psql. Both must resolve to the disposable cluster before running migrations or regression tests. If the worker starts as root, run the cluster commands as a dedicated unprivileged test user. At task completion stop the owned instance with `pg_ctl -D "$task_pg/data" -m fast -w stop`. Use the recorded data directory only.

## Qualify, publish and dispatch

Publish the environment and have Heimdall launch a new child against that revision. In the child, read the fixture issue using gh, reproduce a known failure against the isolated database, apply the fix, run the focused regression, push a disposable branch, open a draft PR and read back its checks. Use a dedicated qualification issue for the acknowledgement and verify its App author on the original thread. Exercise the contracted AWS read and a bounded staging action, verify its effect, and clean up the drill resources. Check an out-of-scope target with a harmless denied probe. Repeat the provider checks after credential renewal and from a second fresh dispatch. Actual bug work uses its own issue and delivery gates.

For a contract that uses the scoped S3 canary, set the approved bucket and prefix, then run the following **inside the child**. Use the actual authorized staging operation as well when the capability is worker recovery or another service. For versioned buckets, clean up the drill object versions through the approved lifecycle or cleanup procedure.

```bash
set -euo pipefail
aws sts get-caller-identity --query '[Account,Arn]'
key="${CANARY_PREFIX%/}/$(python3 -c 'import uuid; print(uuid.uuid4())')"
scratch=$(mktemp -d)
printf 'heimdall qualification\n' > "$scratch/sent"
aws s3api put-object --bucket "$CANARY_BUCKET" --key "$key" --body "$scratch/sent" >/dev/null
trap 'aws s3api delete-object --bucket "$CANARY_BUCKET" --key "$key" >/dev/null' EXIT
aws s3api get-object --bucket "$CANARY_BUCKET" --key "$key" "$scratch/received" >/dev/null
cmp "$scratch/sent" "$scratch/received"
```

For the GitHub canary, run the following with the fixture issue and the accepted local regression fix on a disposable branch. Read the original comment back and compare its author with the registered bot login. Supply seed data, a base branch and a qualification issue from the project contract.

```bash
set -euo pipefail
app() { .venv/bin/python .agents/skills/prepare-heimdall-cloud/scripts/with-github-app "$@"; }
app gh issue view "$FIXTURE_ISSUE" --repo "$HEIMDALL_GH_REPOSITORY"
comment_id=$(app gh api "repos/$HEIMDALL_GH_REPOSITORY/issues/$FIXTURE_ISSUE/comments" \
  -f body="Cloud worker qualification for $TASK_ID" --jq .id)
test "$(app gh api "repos/$HEIMDALL_GH_REPOSITORY/issues/comments/$comment_id" --jq .user.login)" = "$HEIMDALL_GH_BOT"
app git push origin "HEAD:refs/heads/$FIXTURE_BRANCH"
app gh pr create --repo "$HEIMDALL_GH_REPOSITORY" --head "$FIXTURE_BRANCH" --base "$BASE_BRANCH" \
  --draft --title "Qualification $TASK_ID" --body "Disposable regression exercise"
app gh pr checks "$FIXTURE_BRANCH" --repo "$HEIMDALL_GH_REPOSITORY" --watch
```

Heimdall inspects the provider and test receipts himself and records the child run, environment revision, tool versions, database identity, red/green results, GitHub actor and URLs, AWS principal and action receipts, cleanup and renewal. Qualify each capability separately. Keep failed routes open with an owner and repair step. After correction, repeat the failed operation in a fresh child before taking over that route in OAN. Heimdall selects this named environment on subsequent dispatches, passes nonsecret references, checks the child’s actual principals before action and suspends affected grants on drift.

[Codex Cloud environments](https://learn.chatgpt.com/docs/environments/cloud-environments) · [GitHub App installation credentials](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app) · [AWS workload roles](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-role.html)
