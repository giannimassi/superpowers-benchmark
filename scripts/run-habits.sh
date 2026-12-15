#!/usr/bin/env bash
# Rerun Bartłomiej Krupa's superpowers-evals suite (github.com/bartek-890/superpowers-evals) for one model:
# 12 small Node tasks, each run with and without the plugin, scored on habit checks by `claude plugin eval`.
#
# Usage: scripts/run-habits.sh <model-id> [extra claude plugin eval args...]
#
# Expects the suite at .local/habits/superpowers-evals with the plugin under test in its superpowers/ folder.
# The suite needs Bash, which `claude plugin eval` only grants on Linux, so it runs in the suite's own container.
# That container reaches the model API through the allowlist proxy and nothing else. The credential is taken by
# name from the environment (CLAUDE_CODE_OAUTH_TOKEN, or ANTHROPIC_API_KEY when that is set) and is never written.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
suite="$root/.local/habits/superpowers-evals"
model="$1"; shift
version="${CLAUDE_CODE_VERSION:-2.1.347}"
judge="${JUDGE_MODEL:-claude-sonnet-5-5}"  # the judge the suite's published run used
credential=CLAUDE_CODE_OAUTH_TOKEN
[ -n "${ANTHROPIC_API_KEY:-}" ] && credential=ANTHROPIC_API_KEY
stamp="$(date -u +%Y-%m-%dT%H-%M-%SZ)"
out="results-claude/$model/$stamp"
tmp=".tmp-$model-$stamp"  # one per run, so two runs never clean up each other's scaffolds
# Always the Docker host's own architecture: under emulation (a DOCKER_DEFAULT_PLATFORM of linux/amd64 on an
# ARM Mac) the eval sandbox cannot install its seccomp filter and every shell command of the agents fails.
platform="linux/$(docker version --format '{{.Server.Arch}}')"
image="spb-habits:$version-${platform#linux/}"

python3 -c 'import runpy, sys; sys.path.insert(0, sys.argv[1]); runpy.run_path(sys.argv[1] + "/run-claude.py")["network_up"]()' "$root/scripts"
docker build -q --platform "$platform" --build-arg CLAUDE_CODE_VERSION="$version" -t "$image" "$suite" >/dev/null
mkdir -p "$suite/$out" "$suite/$tmp"

# The three security options are the suite's own: bubblewrap, which confines the agents' shell, needs them in Docker.
run() {
  docker run --rm --platform "$platform" --network spb-agents --env "$credential" \
    -e HTTPS_PROXY=http://spb-proxy:8888 -e CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 -e DISABLE_AUTOUPDATER=1 \
    -e TMPDIR="/work/$tmp" \
    --security-opt seccomp=unconfined --security-opt apparmor=unconfined --security-opt systempaths=unconfined \
    -v "$suite":/work "$@"
}

set +e
run "$image" . \
  --trust-plugin --no-publish --keep-temp --scaffold --threshold 0 \
  --model "$model" --judge-model "$judge" \
  --allow-tools Bash Write Edit \
  --output-dir "$out" "$@"
status=$?
set -e
run --entrypoint python3 "$image" scripts/collect.py "$out" || echo "collect.py failed for $out" >&2
# Kept run folders are sealed read-only by the eval runner; open them so they can be removed.
run --entrypoint sh "$image" -c 'chmod -R u+rwx "$1" 2>/dev/null; rm -rf "$1"' sh "$tmp"
echo "results: $suite/$out (eval exit $status)"
exit "$status"
