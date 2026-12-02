#!/usr/bin/env bash
# Job `changes` of ci.yml: decides which CI jobs run, so a change only pays for the jobs it can break.
# Writes `<job>=true|false` to $GITHUB_OUTPUT for contracts, ai, api, mcp, web (web-e2e follows web).
#
# Env: EVENT (github.event_name), SHA (github.sha), BEFORE (github.event.before, push only), REPO, GH_TOKEN.
# Local test: GITHUB_OUTPUT=/dev/stdout EVENT=push BEFORE=<old sha> SHA=<new sha> SKIP_PR_LOOKUP=1 bash .github/scripts/ci-changes.sh
set -euo pipefail

JOBS=(contracts ai api mcp web)
summary="${GITHUB_STEP_SUMMARY:-/dev/null}"

all_jobs() {
  for job in "${JOBS[@]}"; do echo "$job=$1" >> "$GITHUB_OUTPUT"; done
}

# 1. A push to main whose commit came from a merged pull request whose last CI run passed: that run already tested the
#    change. A pull request whose CI never ran (Actions blocked on 02/12, PR #53) or failed does not count.
if [[ "$EVENT" == "push" && -z "${SKIP_PR_LOOKUP:-}" ]]; then
  mapfile -t merged < <(gh api "repos/$REPO/commits/$SHA/pulls" \
    --jq '.[] | select(.merged_at != null) | "\(.number) \(.head.sha)"' 2>/dev/null || true)
  for pr in "${merged[@]}"; do
    number="${pr%% *}"
    head_sha="${pr#* }"
    conclusion=$(gh api "repos/$REPO/actions/runs?head_sha=$head_sha&event=pull_request" \
      --jq '[.workflow_runs[] | select(.name == "ci")] | sort_by(.created_at) | last | .conclusion // ""' 2>/dev/null || true)
    if [[ "$conclusion" == "success" ]]; then
      echo "Commit $SHA came from pull request #$number, whose CI passed: no job runs." | tee -a "$summary"
      all_jobs false
      exit 0
    fi
    echo "Pull request #$number has no passing CI run (last: ${conclusion:-none}): the jobs run here." | tee -a "$summary"
  done
fi

# 2. The changed files. A pull request is checked out as its merge commit, whose first parent is the base branch.
if [[ "$EVENT" == "pull_request" ]]; then
  base="HEAD^1"
  head="HEAD"
else
  base="${BEFORE:-}"
  head="$SHA"
  if [[ -z "$base" || "$base" =~ ^0+$ ]] || ! git cat-file -e "$base^{commit}" 2>/dev/null; then
    echo "No earlier commit to compare with: every job runs." | tee -a "$summary"
    all_jobs true
    exit 0
  fi
fi
mapfile -t files < <(git diff --name-only "$base" "$head")

changed() { # true when a changed path matches the extended regex $1
  ((${#files[@]})) && printf '%s\n' "${files[@]}" | grep -Eq "$1"
}

# 3. A change of the CI itself runs everything, so the new rules are tested once.
if changed '^\.github/(workflows/ci\.yml|scripts/ci-changes\.sh)$'; then
  echo "The CI changed: every job runs." | tee -a "$summary"
  all_jobs true
  exit 0
fi

# 4. What each job reads. Keep in step with the tests: a test that reads a new folder needs it here.
declare -A reads=(
  # pnpm contracts:check regenerates the TS types and both Pydantic copies with services/ai's environment.
  [contracts]='^(contracts/|services/(ai|api)/app/schemas/|services/ai/(pyproject\.toml|uv\.lock)$|package\.json$|pnpm-(lock|workspace)\.yaml$)'
  # The ai tests read contracts/ (examples, bundle) and docs/contracts/ai.md.
  [ai]='^(services/ai/|contracts/|docs/contracts/)'
  # The api tests and infra/tests read contracts/, docs/contracts/, infra/, the workflows, eval/ and two files of
  # services/ai (the generated models and the classify prompt).
  [api]='^(services/api/|contracts/|docs/contracts/|infra/|\.github/workflows/|eval/|services/ai/app/(schemas|classify)/)'
  # The mcp tests read contracts/examples and contracts/generated.
  [mcp]='^(services/mcp/|contracts/)'
  # The web app imports @refundguard/contracts; the lockfile and .nvmrc change its install.
  [web]='^(apps/web/|contracts/|package\.json$|pnpm-(lock|workspace)\.yaml$|\.nvmrc$)'
)

echo "Changed files: ${#files[@]}" >> "$summary"
for job in "${JOBS[@]}"; do
  if changed "${reads[$job]}"; then run=true; else run=false; fi
  echo "$job=$run" >> "$GITHUB_OUTPUT"
  echo "- $job: $run" | tee -a "$summary"
done
