#!/usr/bin/env bash
# Run on an authorized domestic machine, not GitHub-hosted runners.
# Default is a read-only network probe. Publishing is opt-in after source permissions are confirmed.
set -euo pipefail
umask 077

mode="${1:---probe}"
case "$mode" in
  --probe|--publish) ;;
  *) echo "Usage: $0 [--probe|--publish]" >&2; exit 2 ;;
esac
if [[ -z "${VWORLD_API_KEY:-}" ]]; then
  echo "VWORLD_API_KEY is missing" >&2
  exit 1
fi

python_bin="${BROKER_PYTHON:-python3}"
state_dir="${XDG_STATE_HOME:-$HOME/.local/state}/sunho-broker"
mkdir -p "$state_dir"
exec 9>"$state_dir/refresh.lock"
if ! flock -n 9; then
  echo "Another broker update is running; skipped"
  exit 0
fi
tmp="$(mktemp -d "$state_dir/run.XXXXXXXX")"
trap 'rm -rf -- "$tmp"' EXIT
repo="ppiopp0316-tech/ppiopp0316-tech-apt_sunho"
export GIT_TERMINAL_PROMPT=0
if [[ "$mode" == "--publish" ]]; then
  # Set up a repository-scoped, write-enabled credential via GitHub first.
  remote="git@github.com:$repo.git"
else
  remote="https://github.com/$repo.git"
fi
git clone --depth 1 --single-branch --branch main --quiet "$remote" "$tmp/repo"
cd "$tmp/repo"
"$python_bin" cloud/vworld-probe/probe.py
if [[ "$mode" == "--probe" ]]; then
  echo "Probe complete; no data published."
  exit 0
fi

"$python_bin" scripts/refresh_broker_vworld.py
# Never publish a partial or unvalidated snapshot; collector exits nonzero on errors.
# A successful run with unchanged content does not need to redeploy the site.
if git diff --quiet -- broker_vworld.csv.gz; then
  echo "Validated snapshot unchanged; no deploy required."
  exit 0
fi
git add -- broker_vworld.csv.gz broker_vworld_meta.json
git -c user.name="sunho-broker-update" -c user.email="sunho-broker-update@users.noreply.github.com" commit -m "Refresh verified nationwide broker data"
# No force: concurrent updates to main are preserved. Next scheduled run starts from fresh main.
git push origin HEAD:main
echo "Validated nationwide snapshot published."
