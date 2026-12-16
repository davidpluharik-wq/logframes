#!/usr/bin/env bash
# Publish logframes 0.1.0 to github.com/davidpluharik-wq/logframes.
#
# Safe to run twice: each step checks whether it already happened. It never
# force-pushes and never touches any other repository.

set -euo pipefail

cd "$(dirname "$0")"

REPO="davidpluharik-wq/logframes"
DESCRIPTION="Groups journald, nginx and JSON logs into deterministic incident frames by windowed error counts; offline, no ML."
TOPICS='{"names":["logs","log-analysis","incident-response","journald","nginx","observability","sre","cli"]}'
TAG="v0.1.0"

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }
ok()  { printf '  ok  %s\n' "$*"; }
skip() { printf '  --  %s\n' "$*"; }

say "Checking local repository"
if [ "$(git branch --show-current)" != "main" ] || [ -n "$(git status --porcelain)" ]; then
  echo "  Publish requires main with all changes committed." >&2
  exit 1
fi
EXPECTED_REMOTE="https://github.com/$REPO.git"
if [ "$(git remote get-url --push origin)" != "$EXPECTED_REMOTE" ]; then
  echo "  Expected origin push URL: $EXPECTED_REMOTE" >&2
  exit 1
fi
if git rev-parse -q --verify "refs/tags/$TAG" >/dev/null; then
  if [ "$(git rev-parse "$TAG^{commit}")" != "$(git rev-parse HEAD)" ]; then
    echo "  $TAG points to a different commit; review the release version before publishing." >&2
    exit 1
  fi
fi

say "Checking authentication"
LOGIN=$(gh api user --jq .login)
if [ "$LOGIN" != "davidpluharik-wq" ]; then
  echo "  Logged in as $LOGIN, expected davidpluharik-wq." >&2
  echo "  Run: gh auth login -h github.com" >&2
  exit 1
fi
ok "authenticated as $LOGIN"

say "Checking the repository exists"
if gh repo view "$REPO" >/dev/null 2>&1; then
  ok "repository exists"
else
  gh repo create "$REPO" --public --description "$DESCRIPTION"
  ok "created public repository $REPO"
fi

say "Pushing main"
git push -u origin main
ok "main pushed"

say "Setting repository metadata"
DESCRIPTION_JSON=${DESCRIPTION//\\/\\\\}
gh api -X PATCH "repos/$REPO" -f description="$DESCRIPTION_JSON" >/dev/null
ok "description set"
gh api -X PUT "repos/$REPO/topics" --input - <<<"$TOPICS" >/dev/null
ok "8 topics set"

say "Tagging $TAG"
if git rev-parse -q --verify "refs/tags/$TAG" >/dev/null; then
  skip "tag $TAG already exists locally"
else
  git tag -a "$TAG" -m "logframes 0.1.0"
  ok "tagged $TAG"
fi
git push origin "$TAG"
ok "tag pushed"

say "Creating the release"
if gh release view "$TAG" -R "$REPO" >/dev/null 2>&1; then
  skip "release $TAG already exists"
else
  gh release create "$TAG" --verify-tag -R "$REPO" --title "logframes 0.1.0" --notes-file - <<'NOTES'
First release. Groups journald JSON, nginx access/error and JSON-line logs into
deterministic incident frames using fixed-window error counts; zero runtime
dependencies.

### What it does

- `logframes frames FILE...` parses mixed log files (or `-` for stdin), aligns
  events to fixed windows, marks windows hot at a configurable error threshold,
  merges neighbouring hot windows into incident frames and prints frames with
  counts, services, message signatures and a burst factor.
- `logframes check FILE...` prints one line per frame and exits 1 when any frame
  is reported, 0 otherwise.
- `logframes stats FILE...` summarizes events, time range, services, top
  signatures and window statistics.
- Options `--window`, `--threshold`, `--gap`, `--top`, `--since`, `--until`,
  `--format` and `--json` control parsing and output; malformed lines are
  reported as parse issues without stopping the run.
- Exit 0 clean or completed, 1 frames found by `check`, 2 usage, I/O or option
  errors.

### Notes

- Python 3.9+, zero runtime dependencies, MIT licensed.
- Read-only and offline: it never writes files, starts subprocesses or opens
  sockets. No ML, sampling or nondeterministic scoring.
- The checked-in `examples/` reproduce the README output; the suite covers the
  parsers, window/frame analysis, renderers and CLI on Python 3.9, 3.11, 3.13
  and 3.14.
NOTES
  ok "release published"
fi

say "Done"
printf '  repo     https://github.com/%s\n' "$REPO"
printf '  release  https://github.com/%s/releases/tag/%s\n' "$REPO" "$TAG"
printf '  actions  https://github.com/%s/actions\n' "$REPO"
cat <<'NEXT'

Next: wait for CI to finish on Python 3.9, 3.11, 3.13 and 3.14. Once it is green,
add this line under the first heading in README.md and commit:

  [![CI](https://github.com/davidpluharik-wq/logframes/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/davidpluharik-wq/logframes/actions/workflows/ci.yml)

Only add the badge if the run passed; a red badge is worse than no badge.
NEXT
