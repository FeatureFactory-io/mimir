#!/usr/bin/env bash
# Exercise a reviewed regression against both revisions in a disposable local PostgreSQL cluster.
set -euo pipefail
project=$(pwd)
python3 -m venv /tmp/heimdall-api
/tmp/heimdall-api/bin/pip install -q boto3
/tmp/heimdall-api/bin/python -m scripts.operations.engineering_qualification
task=/tmp/engineering-task.json
revision=$(jq -er .revision "$task")
node=$(jq -er .test "$task")
file=${node%%::*}
git -c 'credential.helper=!gh auth git-credential' fetch --depth=2 origin "$revision"
unset GH_TOKEN
git worktree add --quiet --detach /tmp/repair-before "$revision^1"
git worktree add --quiet --detach /tmp/repair-after "$revision"
git diff --name-only "$revision^1" "$revision" -- "$file" | grep -Fx "$file"
git show "$revision:$file" > "/tmp/repair-before/$file"

export DEBIAN_FRONTEND=noninteractive
apt-get -o Acquire::Retries=3 update -qq
apt-get -o Acquire::Retries=3 install -y -qq postgresql-16 postgresql-client-16 ripgrep graphviz python3-venv > /tmp/heimdall-apt.log
python3 -m venv /tmp/heimdall-setup
/tmp/heimdall-setup/bin/pip install -q uv==0.9.18
uv=/tmp/heimdall-setup/bin/uv
"$uv" python install 3.14
"$uv" venv --python 3.14 --seed /tmp/engineering-python
py=/tmp/engineering-python/bin/python
cd /tmp/repair-after
"$py" -m pip install --disable-pip-version-check -q -r requirements.txt -r requirements-facade.txt pytest-cov pytest-html
"$py" -m playwright install --with-deps chromium >/tmp/heimdall-browser.log
"$py" - <<'PY'
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    browser=pw.chromium.launch()
    try:
        page=browser.new_page()
        page.set_content("<title>Mimir engineering environment</title>")
        assert page.title()=="Mimir engineering environment"
    finally:
        browser.close()
PY

pgbin=/usr/lib/postgresql/16/bin
pgdir=$(mktemp -d)
chown postgres:postgres "$pgdir"
runuser -u postgres -- "$pgbin/initdb" -A trust -U huginn -D "$pgdir/data" > /tmp/heimdall-initdb.log
runuser -u postgres -- "$pgbin/pg_ctl" -D "$pgdir/data" -l "$pgdir/postgres.log" -o "-k $pgdir -p 55432 -c listen_addresses=''" -w start
trap 'runuser -u postgres -- "$pgbin/pg_ctl" -D "$pgdir/data" -m fast stop >/dev/null' EXIT
export PGHOST="$pgdir" PGPORT=55432 PGUSER=huginn
"$pgbin/createdb" mimir_test
export DATABASE_URL="postgresql://huginn@/mimir_test?host=$PGHOST&port=$PGPORT"
export MIMIR_ENV=test DJANGO_SETTINGS_MODULE=mimir.settings
"$py" manage.py migrate --noinput >/tmp/heimdall-migrations.log
"$py" -VV
"$py" -m django --version
"$pgbin/psql" -d mimir_test -Atc 'show server_version'
"$pgbin/pg_dump" --version
"$pgbin/pg_restore" --version
rg --version | head -1
dot -V
aws --version
gh --version | head -1
codex --version
cd /tmp/repair-before
set +e
"$py" -m pytest -q "$node" --junitxml=/tmp/before.xml >/tmp/heimdall-before.log 2>&1
status=$?
set -e
test "$status" = 1
"$py" - <<'PY'
import os,xml.etree.ElementTree as ET
rows=ET.parse("/tmp/before.xml").findall(".//testcase")
(case,)=rows
failure=case.find("failure")
if failure is None or os.environ["HEIMDALL_EXPECTED_FAILURE"] not in "".join(failure.itertext()):
    raise ValueError("Original regression did not fail for the assigned reason")
print("Reproduced original regression",case.attrib["name"])
PY
cd /tmp/repair-after
"$py" -m pytest -q "$node" --junitxml=/tmp/after.xml
cd "$project"
"$py" -m scripts.operations.engineering_result
