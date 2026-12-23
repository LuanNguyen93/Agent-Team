#!/usr/bin/env bash
# Tests the wiring around the hook kernel: hook.sh, hooks.json and the
# session-routing.sh report. What the guards decide is tested in
# kernel/rust/tests.
#
# Uses a stub kernel, so it needs neither cargo nor a released binary.

set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
HOOK="$ROOT/scripts/hook.sh"
PASS=0
FAIL=0
ok()   { PASS=$((PASS+1)); printf '  ok   %s\n' "$1"; }
nope() { FAIL=$((FAIL+1)); printf '  FAIL %s\n     %s\n' "$1" "$2"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else nope "$1" "expected '$2' got '$3'"; fi; }

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
unset AGENT_TEAM_HOOK_BIN AGENT_TEAM_NO_AUTOROUTE

cat > "$TMP/stub" <<'STUB'
#!/usr/bin/env bash
[ "$1" = "--build-info" ] && exit 0
printf 'event=%s payload=%s' "$1" "$(cat)"
echo "reason" >&2
exit 2
STUB
chmod +x "$TMP/stub"

# A plugin copy whose kernel/ this test controls.
mkdir -p "$TMP/plugin/scripts" "$TMP/plugin/kernel/bin"
cp "$ROOT/scripts/hook.sh" "$ROOT/scripts/session-routing.sh" "$ROOT/scripts/agy-lib.sh" "$TMP/plugin/scripts/"
BARE="$TMP/plugin/scripts"

OUT="$(printf '{"a":1}' | AGENT_TEAM_HOOK_BIN="$TMP/stub" bash "$HOOK" PreToolUse 2>"$TMP/err")"; RC=$?
check "event, stdin and stdout pass through" 'event=PreToolUse payload={"a":1}' "$OUT"
check "exit 2 passes through, or nothing could ever block" 2 "$RC"
check "stderr passes through" reason "$(cat "$TMP/err")"

OUT="$(printf '{}' | bash "$BARE/hook.sh" PreToolUse 2>&1)"; RC=$?
check "a missing kernel fails open and silent" "0:" "$RC:$OUT"

bash "$BARE/hook.sh" recall x >/dev/null 2>"$TMP/err"; RC=$?
check "recall says so when it cannot search" "1:recall unavailable" "$RC:$(cut -c1-18 "$TMP/err")"
bash "$BARE/hook.sh" handoff >/dev/null 2>"$TMP/err"; RC=$?
check "handoff says so when it cannot look" "1:handoff unavailable" "$RC:$(cut -c1-19 "$TMP/err")"
for event in Stop SessionStart; do
  OUT="$(printf '{}' | bash "$BARE/hook.sh" "$event" 2>&1)"; RC=$?
  check "$event without a kernel is silent" "0:" "$RC:$OUT"
done
for event in SessionStart PreToolUse PostToolUse PreInvocation Stop; do
  OUT="$(printf '{}' | bash "$BARE/hook.sh" agy "$event" 2>&1)"; RC=$?
  check "Antigravity $event without a kernel answers {}" "0:{}" "$RC:$OUT"
done
printf '#!/bin/sh\nexit 126\n' > "$TMP/broken"; chmod +x "$TMP/broken"
OUT="$(printf '{}' | AGENT_TEAM_HOOK_BIN="$TMP/broken" bash "$HOOK" agy Stop 2>&1)"; RC=$?
check "Antigravity gets {} from a kernel that cannot start" "0:{}" "$RC:$OUT"
printf '#!/usr/bin/env bash\nprintf "%%s|" "$@"\n' > "$TMP/args"; chmod +x "$TMP/args"
check "recall passes every word on" "recall|a b|c|" "$(AGENT_TEAM_HOOK_BIN="$TMP/args" bash "$HOOK" recall "a b" c)"

OUT="$(bash "$BARE/hook.sh" --check)"; RC=$?
check "--check fails when the kernel is missing" 1 "$RC"
case "$OUT" in *missing*) ok "--check says why" ;; *) nope "--check says why" "$OUT" ;; esac

printf 'not a program' > "$TMP/broken"; chmod +x "$TMP/broken"
AGENT_TEAM_HOOK_BIN="$TMP/broken" bash "$HOOK" --check >/dev/null 2>&1
check "--check fails on a kernel that does not run" 1 "$?"

chmod -x "$TMP/stub"
AGENT_TEAM_HOOK_BIN="$TMP/stub" bash "$HOOK" --check >/dev/null 2>&1
check "--check repairs a lost executable bit" 0 "$?"

OUT="$(printf '{}' | bash "$BARE/session-routing.sh")"
case "$OUT" in *"guards are OFF"*) ok "session start reports guards that cannot run" ;; *) nope "session start reports guards that cannot run" "$OUT" ;; esac
OUT="$(printf '{}' | AGENT_TEAM_HOOK_BIN="$TMP/stub" bash "$BARE/session-routing.sh")"
case "$OUT" in *"guards are OFF"*) nope "session start is quiet when they can" "$OUT" ;; *workflow-router*) ok "session start is quiet when they can" ;; *) nope "session start is quiet when they can" "$OUT" ;; esac
OUT="$(printf '{}' | AGENT_TEAM_HOOK_BIN="$TMP/stub" bash "$BARE/session-routing.sh")"
case "$OUT" in *CLAUDE.md*"finishing steps"*) ok "session start points at the user's own finishing steps" ;; *) nope "session start points at the user's own finishing steps" "$OUT" ;; esac
OUT="$(printf '{}' | AGENT_TEAM_NO_AUTOROUTE=1 bash "$BARE/session-routing.sh")"
case "$OUT" in *workflow-router*) nope "the routing opt-out does not hide the warning" "$OUT" ;; *"guards are OFF"*) ok "the routing opt-out does not hide the warning" ;; *) nope "the routing opt-out does not hide the warning" "$OUT" ;; esac
OUT="$(printf '{}' | AGENT_TEAM_NO_AUTOROUTE=1 AGENT_TEAM_HOOK_BIN="$TMP/stub" bash "$BARE/session-routing.sh")"
check "the routing opt-out is silent when the kernel runs" "" "$OUT"
OUT="$(printf '{"conversationId":"c"}' | bash "$BARE/session-routing.sh")"
case "$OUT" in *"guards are OFF"*) ok "Antigravity is told too" ;; *) nope "Antigravity is told too" "$OUT" ;; esac

# The point of the kernel: one process per event, no node anywhere.
for event in UserPromptSubmit PreToolUse PostToolUse PostToolUseFailure Stop StopFailure SessionStart; do
  check "$event is registered exactly once" 1 "$(grep -c "hook.sh $event\"" "$ROOT/hooks/hooks.json")"
done
check "hooks.json runs only the kernel, session start and the gates" 9 \
  "$(grep -c '"command": "bash ' "$ROOT/hooks/hooks.json")"
if grep -v '^ *#' "$HOOK" | grep -Eq '\bnode\b|\$\((cat|uname|dirname|sed)'; then
  nope "hook.sh forks nothing on the hot path" "found a subprocess"
else ok "hook.sh forks nothing on the hot path"; fi

printf '\n%s passed, %s failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
