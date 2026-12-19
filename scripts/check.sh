#!/usr/bin/env bash
# The local check: the steps of the Lint and CI workflows on this machine. It is the proof of a change while the
# repository is private and no workflow runs (STANDARDS.md, CI and release standard, rule 7).
#
#   bash scripts/check.sh
#
# Each step reads ok, skipped, incomplete or fail in the one CHECK line. A step whose tool is missing is incomplete,
# never ok: the script installs nothing and downloads nothing. Exit 0 only when no step failed and none is incomplete.
set -u
cd "$(dirname "$0")/.." || exit 2
RESULT=""
BAD=0
LOG="$(mktemp)"
trap 'rm -f "$LOG"' EXIT

note() { RESULT="$RESULT $1=$2"; [ "$2" = ok ] || [ "$2" = skipped ] || BAD=1; }
have() { command -v "$1" >/dev/null 2>&1; }
# run <name> <command...>: ok when the command succeeds, fail (with its output) otherwise
run() {
    local name="$1"; shift
    if "$@" >"$LOG" 2>&1; then note "$name" ok; else note "$name" fail; echo "--- $name"; cat "$LOG"; fi
}
# zero <name> <command...>: as run, and a line that reads as a warning fails the step too
zero() {
    local name="$1"; shift
    if "$@" >"$LOG" 2>&1 && ! grep -Eiq '(^|[^a-z])warning([^a-z]|$)' "$LOG"; then note "$name" ok
    else note "$name" fail; echo "--- $name"; cat "$LOG"; fi
}

if have python3; then run repo python3 scripts/check_repo.py; else note repo incomplete; fi
# the reMarkable menu file as qmldiff reads it (with Qt's qmlformat, if installed, the inserted QML is parsed too)
if have python3; then run qmd python3 scripts/check_qmd.py remarkable/rmobsidian-3.29.qmd; else note qmd incomplete; fi

if have markdownlint-cli2; then run markdown markdownlint-cli2 "**/*.md" "#**/node_modules"
else note markdown incomplete; fi

if have yamllint; then run yaml yamllint --strict -c .yamllint.yaml .; else note yaml incomplete; fi
if have actionlint; then run workflows actionlint; else note workflows incomplete; fi

mapfile -t SHELL_SCRIPTS < <(git ls-files '*.sh')
if have shellcheck; then run shell shellcheck --severity=warning "${SHELL_SCRIPTS[@]}"; else note shell incomplete; fi

if [ -f plugin/package.json ]; then
    if have npm && [ -d plugin/node_modules ]; then
        plugin_lint() { (cd plugin && npx --no-install eslint --max-warnings 0 .); }
        zero plugin-lint plugin_lint
        zero plugin-build npm --prefix plugin run build
    else note plugin-lint incomplete; note plugin-build incomplete; fi
    # Node's own test runner, on the TypeScript as it is: no package is needed
    if have node; then run plugin-test npm --prefix plugin test; else note plugin-test incomplete; fi
    # asks the npm registry for advisories against the packages the lock file names; it installs nothing
    if have npm; then run plugin-audit npm --prefix plugin audit; else note plugin-audit incomplete; fi
fi

mapfile -t APPS < <(git ls-files 'remarkable/*/build.sh')
if [ "${#APPS[@]}" -gt 0 ]; then
    RCC="${RCC:-$(command -v rcc || ls /usr/lib/qt6/libexec/rcc 2>/dev/null || true)}"
    if [ -n "$RCC" ]; then
        for app in "${APPS[@]}"; do RCC="$RCC" run "remarkable-$(basename "$(dirname "$app")")" sh "$app"; done
    else note remarkable-app incomplete; fi
fi

echo "CHECK$RESULT"
exit "$BAD"
