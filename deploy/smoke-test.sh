#!/usr/bin/env bash
# Quick check that a running Basecamp server answers correctly. Run from anywhere:
#
#   ./deploy/smoke-test.sh 35.88.100.87          (or a full URL such as http://localhost:5000)
#
# Public pages must return 200, pages that need a login must redirect (302) to the
# login page, and an unknown address must return 404. Exits non-zero if anything is off.
set -uo pipefail

TARGET="${1:-}"
[ -n "$TARGET" ] || { echo "Usage: $0 <public-ip-or-url>" >&2; exit 1; }
case "$TARGET" in http://*|https://*) BASE="${TARGET%/}" ;; *) BASE="http://${TARGET}" ;; esac

failures=0
check() {  # check <path> <expected-status>
  local code
  code=$(curl -s -o /dev/null -m 10 -w '%{http_code}' "${BASE}$1") || code="no response"
  if [ "$code" = "$2" ]; then
    printf '  ok    %-24s %s\n' "$1" "$code"
  else
    printf '  FAIL  %-24s got %s, expected %s\n' "$1" "$code" "$2"
    failures=$((failures + 1))
  fi
}

echo "==> Smoke test: ${BASE}"
for path in / /objectives /login /signup /api/health /static/css/site.css; do check "$path" 200; done
for path in /gear /loadouts /trips /trips/plan /friends /summit-log /summit-log.csv; do check "$path" 302; done
check /this-page-does-not-exist 404

if [ "$failures" -ne 0 ]; then
  echo "${failures} check(s) failed." >&2
  exit 1
fi
echo "All checks passed."
