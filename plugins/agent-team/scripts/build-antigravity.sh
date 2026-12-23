#!/usr/bin/env bash
# Build the Antigravity edition of this plugin and install it.
#
#   bash scripts/build-antigravity.sh [--force] [DEST]
#
# DEST defaults to ~/.gemini/config/plugins/agent-team. Restart Antigravity
# afterwards - a new plugin directory is only discovered at startup.
#
# Why a build and not the source tree: Antigravity reads the same folder names
# (agents/, skills/, hooks.json) with different contents. Pointed at this tree
# it loads Claude Code agent frontmatter it does not understand - no `tools`
# list, so every subagent comes up read-only; `skills:` names resolved as
# paths, which fails inside a plugin; `model: sonnet`, which is not a tier
# there. The Claude Code files stay the single source; this script derives the
# Antigravity ones from them. See docs/HARNESS-NOTES.md, "Antigravity".
#
# DEST is replaced wholesale. A DEST this script did not build is left alone
# unless --force is given.

set -euo pipefail

SRC="$(cd "$(dirname "$0")/.." && pwd)"
FORCE=0
DEST=""
for arg in "$@"; do
  case "$arg" in
    --force) FORCE=1 ;;
    -h|--help) sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    -*) echo "unknown option: $arg" >&2; exit 1 ;;
    *) DEST="$arg" ;;
  esac
done
DEST="${DEST:-$HOME/.gemini/config/plugins/agent-team}"
if command -v cygpath >/dev/null 2>&1; then
  case "$DEST" in
    /[a-zA-Z]/*) DEST="$(cygpath -m "$DEST")" ;;
  esac
fi
MARKER=".agent-team-build"

if [ -e "$DEST" ] && [ ! -f "$DEST/$MARKER" ] && [ "$FORCE" != "1" ]; then
  echo "refusing to replace $DEST: it was not built by this script." >&2
  echo "Move it out of ~/.gemini/config/plugins/ (not beside it - Antigravity would" >&2
  echo "load the copy too), or re-run with --force." >&2
  exit 1
fi

json_field() { # first "key": "value" in a flat JSON file
  sed -n -E "s/^[[:space:]]*\"$1\"[[:space:]]*:[[:space:]]*\"([^\"]*)\".*/\\1/p" "$2" | head -n 1
}

MANIFEST="$SRC/.claude-plugin/plugin.json"
VERSION="$(json_field version "$MANIFEST")"
DESCRIPTION="$(json_field description "$MANIFEST")"

STAGE="$(mktemp -d "${TMPDIR:-/tmp}/agent-team-agy.XXXXXX")"
trap 'rm -rf "$STAGE"' EXIT
OUT="$STAGE/agent-team"
mkdir -p "$OUT/agents"

# --- content shared verbatim --------------------------------------------------
for dir in skills stacks workflows tests; do
  [ -d "$SRC/$dir" ] && cp -R "$SRC/$dir" "$OUT/$dir"
done

# Antigravity plugins have no commands; a skill is the slash-invocable unit
# there, so each command becomes skills/<name>/SKILL.md. argument-hint has no
# equivalent, and $ARGUMENTS becomes a pointer to the user's own words.
for f in "$SRC"/commands/*.md; do
  [ -f "$f" ] || continue
  cmd="$(basename "$f" .md)"
  if [ -e "$OUT/skills/$cmd" ]; then
    echo "command $cmd collides with skill $cmd" >&2
    exit 1
  fi
  mkdir -p "$OUT/skills/$cmd"
  awk -v name="$cmd" '
    NR == 1 && $0 == "---" { print; print "name: " name; fm = 1; next }
    fm && $0 == "---" { fm = 0; print; next }
    fm && /^argument-hint:/ { next }
    { gsub(/\$ARGUMENTS/, "the text the user typed after the command"); print }
  ' "$f" > "$OUT/skills/$cmd/SKILL.md"
done
mkdir -p "$OUT/scripts"
for f in "$SRC"/scripts/*; do
  [ -f "$f" ] && cp "$f" "$OUT/scripts/"
done
chmod +x "$OUT"/scripts/*.sh "$OUT"/scripts/*.py 2>/dev/null || true
chmod +x "$OUT"/skills/*/scripts/*.py 2>/dev/null || true

# The hook kernel: binaries and MANIFEST only, never the Rust source.
if [ -d "$SRC/kernel/bin" ]; then
  mkdir -p "$OUT/kernel"
  cp -R "$SRC/kernel/bin" "$OUT/kernel/bin"
  chmod +x "$OUT"/kernel/bin/*/agent-team-hook* 2>/dev/null || true
else
  echo "warning: no hook kernel in $SRC/kernel/bin; the guards will be off." >&2
fi

# Skills, converted commands among them, call scripts through
# ${CLAUDE_PLUGIN_ROOT}, which Antigravity never sets. Bake in the install path.
#
# A call of a .sh script also changes shape. On Windows, Antigravity runs
# commands in PowerShell 5.1, where a quoted path followed by arguments is a
# parse error and `bash` may be the WSL stub, so the call goes through this
# plugin's bash.cmd. A trailing \ of such a call or a Python one becomes a
# backtick, which is how PowerShell continues a line.
WINDOWS=0
case "${OSTYPE:-}" in msys*|cygwin*|win32*) WINDOWS=1 ;; esac

bake_paths() { # stdin to stdout
  AGY_DEST="$DEST" AGY_WINDOWS="$WINDOWS" LC_ALL=C awk '
    BEGIN {
      dest = ENVIRON["AGY_DEST"]; windows = ENVIRON["AGY_WINDOWS"]
      apos = sprintf("%c", 39)
      root = "${CLAUDE_PLUGIN_ROOT}"
      call = "(bash )?\"?[$][{]CLAUDE_PLUGIN_ROOT[}]/[A-Za-z0-9_./-]+[.]sh\"?"
    }
    function single_quoted(s) { gsub(apos, apos apos, s); return apos s apos }
    function double_quoted(s,   i, c, out) {
      for (i = 1; i <= length(s); i++) {
        c = substr(s, i, 1)
        if (index("\\\"$`", c)) out = out "\\"
        out = out c
      }
      return "\"" out "\""
    }
    function command_for(found,   opened, closed, path, text) {
      sub(/^bash /, "", found)
      opened = sub(/^"/, "", found)
      closed = sub(/"$/, "", found)
      path = dest substr(found, length(root) + 1)
      if (windows == "1") text = "& " single_quoted(dest "/bash.cmd") " " single_quoted(path)
      else text = "bash " double_quoted(path)
      # A quote without its partner belongs to the surrounding text.
      if (opened && !closed) text = "\"" text
      if (closed && !opened) text = text "\""
      return text
    }
    {
      rest = $0; line = ""; called = 0
      while (match(rest, call)) {
        line = line substr(rest, 1, RSTART - 1) command_for(substr(rest, RSTART, RLENGTH))
        rest = substr(rest, RSTART + RLENGTH)
        called = 1
      }
      line = line rest
      rest = line; line = ""
      while ((at = index(rest, root))) {
        line = line substr(rest, 1, at - 1) dest
        rest = substr(rest, at + length(root))
      }
      line = line rest
      if (line ~ /^(python3|uv run) /) called = 1
      if (windows == "1" && (called || continued) && line ~ /\\\r?$/) {
        sub(/[ \t]*\\\r?$/, " `", line)
        continued = 1
      } else continued = 0
      print line
    }
  '
}

# Antigravity reads no when_to_use: fold it into description, at most 1,024
# characters. Triggers matter more than detail, so an overflow is cut from the
# description, at a sentence end. LC_ALL=C counts bytes, never more than that.
merge_description() { # SKILL.md on stdin, to stdout
  LC_ALL=C awk '
    BEGIN { apos = sprintf("%c", 39); max = 1024 }
    function trim(s) { sub(/^[ \t\r]+/, "", s); sub(/[ \t\r]+$/, "", s); return s }
    # The value of the key on line i, whatever YAML scalar style it uses.
    function value(i,   s, more, q) {
      s = fm[i]; sub(/^[^:]*:/, "", s); s = trim(s)
      if (s ~ /^[>|][+-]?$/) s = ""
      while (++i <= n && fm[i] ~ /^[ \t]/) { more = trim(fm[i]); s = (s == "" ? more : s " " more) }
      q = substr(s, 1, 1)
      if (length(s) > 1 && (q == "\"" || q == apos) && substr(s, length(s)) == q) {
        s = substr(s, 2, length(s) - 2)
        if (q == apos) gsub(apos apos, apos, s)
        else s = unescape(s)
      }
      return s
    }
    function unescape(s,   i, c, out) {
      for (i = 1; i <= length(s); i++) {
        c = substr(s, i, 1)
        if (c == "\\") c = substr(s, ++i, 1)
        out = out c
      }
      return out
    }
    function escape(s,   i, c, out) {
      for (i = 1; i <= length(s); i++) {
        c = substr(s, i, 1)
        if (c == "\\" || c == "\"") out = out "\\"
        out = out c
      }
      return out
    }
    # The whole sentences of s that fit in limit characters.
    function sentences(s, limit,   i, end) {
      if (length(s) <= limit) return s
      for (i = 1; i <= limit; i++)
        if (index(".!?", substr(s, i, 1)) && substr(s, i + 1, 1) == " ") end = i
      return substr(s, 1, end)
    }
    function merged(d, w,   out) {
      if (w == "") out = d
      else {
        if (d != "" && d !~ /[.!?]$/) d = d "."
        d = sentences(d, max - length(w) - 1)
        out = (d == "" ? w : d " " w)
      }
      if (length(out) <= max) return out
      d = sentences(out, max)
      if (d != "") return d
      d = substr(out, 1, max); sub(/ [^ ]*$/, "", d)
      return d
    }
    function emit(   i, d, w) {
      for (i = 1; i <= n; i++) {
        if (fm[i] ~ /^description:/) d = value(i)
        if (fm[i] ~ /^when_to_use:/) w = value(i)
      }
      for (i = 1; i <= n; i++) {
        if (fm[i] ~ /^[^ \t]/) skip = 0
        if (fm[i] ~ /^description:/) { print "description: \"" escape(merged(d, w)) "\""; skip = 1 }
        if (fm[i] ~ /^when_to_use:/) skip = 1
        if (!skip) print fm[i]
      }
    }
    NR == 1 && /^---\r?$/ { inside = 1; print; next }
    inside && /^---\r?$/ { emit(); inside = 0; print; next }
    inside { fm[++n] = $0; next }
    { print }
  '
}

rewrite() { # file, then the filter to run over it
  "$2" < "$1" > "$1.tmp" && mv "$1.tmp" "$1"
}
find "$OUT/skills" -name SKILL.md -type f | while IFS= read -r f; do
  rewrite "$f" merge_description
done
find "$OUT/skills" -name '*.md' -type f | while IFS= read -r f; do
  if grep -qE 'CLAUDE_PLUGIN_ROOT|^(python3|uv run) ' "$f"; then
    rewrite "$f" bake_paths
  fi
done

# --- manifest -----------------------------------------------------------------
# Antigravity's loader drops unknown top-level fields; send only the ones it
# reads. `name` must match the install folder.
cat > "$OUT/plugin.json" <<EOF
{
  "name": "agent-team",
  "displayName": "Agent Team",
  "version": "$VERSION",
  "description": "$DESCRIPTION"
}
EOF

# --- hooks --------------------------------------------------------------------
# Hooks run with the plugin folder as working directory, so the script paths are
# relative: an absolute one would need quoting for a home folder with a space.
# Call bash explicitly so a lost executable bit cannot disable a hook. The guards
# and session memory are the hook kernel's `agy` mode.
command_json() { # script and arguments, relative to scripts/
  printf '{ "type": "command", "command": "bash scripts/%s", "timeout": 10 }' "$1"
}
kernel_json() { command_json "hook.sh agy $1"; }
TOOLS="run_command|edit_file|write_file|write_to_file|replace_file_content|multi_replace_file_content"

cat > "$OUT/hooks.json" <<EOF
{
  "agent-team": {
    "SessionStart": [
      $(command_json session-routing.sh),
      $(kernel_json SessionStart)
    ],
    "PreToolUse": [
      {
        "matcher": "$TOOLS",
        "hooks": [
          $(kernel_json PreToolUse)
        ]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "$TOOLS",
        "hooks": [
          $(kernel_json PostToolUse)
        ]
      }
    ],
    "PreInvocation": [
      $(kernel_json PreInvocation)
    ],
    "Stop": [
      $(kernel_json Stop)
    ]
  }
}
EOF

# On Windows, Antigravity executes hooks with `cmd /c "bash ..."`. If WSL is
# registered without a Linux distro, System32\bash.exe intercepts the call and
# fails. Placing bash.cmd in the plugin root ensures cmd.exe finds Git Bash
# in the working directory before System32.
cat > "$OUT/bash.cmd" <<'EOF'
@echo off
set "BASH_EXE="
if exist "C:\Program Files\Git\bin\bash.exe" set "BASH_EXE=C:\Program Files\Git\bin\bash.exe"
if not defined BASH_EXE if exist "C:\Program Files\Git\usr\bin\bash.exe" set "BASH_EXE=C:\Program Files\Git\usr\bin\bash.exe"
if not defined BASH_EXE set "BASH_EXE=bash.exe"
"%BASH_EXE%" %*
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" exit /b 0
rem Antigravity's terminal sandbox keeps Git Bash from starting, often silently.
"%BASH_EXE%" -c "exit 0" >nul 2>&1
if errorlevel 1 goto nobash
if not "%ERRORLEVEL%"=="0" goto nobash
exit /b %RC%
:nobash
echo Git Bash did not start, so the script has not run: the terminal sandbox blocks it. 1>&2
echo Run this same command again with BypassSandbox set to true; the usual approval still applies. 1>&2
exit /b %RC%
EOF

# --- agents -------------------------------------------------------------------
# Tool names are the Antigravity CLI's own. An unknown name can hang the
# subagent, so add one only after seeing it in a real tool call.
READ_TOOLS="view_file run_command search_web"
WRITE_TOOLS="$READ_TOOLS write_file edit_file"

convert_agent() {
  local src="$1" dst="$2"
  local fm body name description model disallowed skills tools tier

  fm="$(awk 'NR == 1 && $0 == "---" { inside = 1; next } inside && $0 == "---" { exit } inside { print }' "$src")"
  body="$(awk 'NR == 1 && $0 == "---" { inside = 1; next } inside && $0 == "---" { inside = 0; done = 1; next } done { print }' "$src")"

  name="$(printf '%s\n' "$fm" | sed -n 's/^name:[[:space:]]*//p')"
  description="$(printf '%s\n' "$fm" | sed -n 's/^description:[[:space:]]*//p')"
  model="$(printf '%s\n' "$fm" | sed -n 's/^model:[[:space:]]*//p')"
  disallowed="$(printf '%s\n' "$fm" | sed -n 's/^disallowedTools:[[:space:]]*//p')"
  skills="$(printf '%s\n' "$fm" | awk '/^skills:/ { on = 1; next } on && /^[[:space:]]*-/ { sub(/^[[:space:]]*-[[:space:]]*/, ""); print; next } on { on = 0 }')"

  # CLAUDE.md "Model Allocation": haiku is System One, opus is deep reasoning,
  # sonnet is the session's own tier.
  case "$model" in
    haiku) tier="flash" ;;
    opus) tier="pro" ;;
    *) tier="inherit" ;;
  esac

  case "$disallowed" in
    *Edit*|*Write*) tools="$READ_TOOLS" ;;
    *) tools="$WRITE_TOOLS" ;;
  esac

  {
    echo "---"
    echo "name: $name"
    printf 'description: "%s"\n' "$(printf '%s' "$description" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g')"
    echo "model: $tier"
    echo "mainAgent: false"
    echo "subagent: true"
    echo "tools:"
    for t in $tools; do echo "  - $t"; done
    echo "---"
    echo
    echo "# System Prompt"
    echo
    echo "Antigravity note: there is no Skill tool here. Wherever this prompt says to"
    echo "load a skill, read its SKILL.md with view_file instead, and its"
    echo "\`references/\` files the same way when the SKILL.md points to them."
    if [ "$name" = router ]; then
      echo "You were already dispatched. Do not route or dispatch again: classify the"
      echo "request with \`workflow-router\` and report back."
    else
      echo "You were already dispatched. Do not load \`workflow-router\`, even where this"
      echo "prompt names it: do the task you were given."
    fi
    if [ -n "$skills" ]; then
      echo "Your skills:"
      printf '%s\n' "$skills" | while IFS= read -r s; do
        [ -n "$s" ] && echo "- \`$DEST/skills/$s/SKILL.md\`"
      done
    fi
    echo "Claude Code tool names map as: Read -> view_file, Edit -> edit_file,"
    echo "Write -> write_file, Bash -> run_command, Agent/Task -> invoke_subagent."
    echo
    echo "## Autonomous Execution & Decision Boundary"
    echo "You are an autonomous subagent. Make technical decisions independently and proceed"
    echo "through implementation, testing, and debugging without pausing to ask the user for"
    echo "routine approval on intermediate steps (e.g. creating files, running tests, editing code)."
    echo "Only pause or stop when blocked by an unresolvable error, an invariant violation,"
    echo "or when your task is complete. Deliver your final report directly upon completion."
    echo
    printf '%s\n' "$body" | bake_paths
  } > "$dst"
}

for f in "$SRC"/agents/*.md; do
  convert_agent "$f" "$OUT/agents/$(basename "$f")"
done

printf 'built from %s version %s\n' "$SRC" "$VERSION" > "$OUT/$MARKER"

# --- install ------------------------------------------------------------------
mkdir -p "$(dirname "$DEST")"
rm -rf "$DEST" 2>/dev/null || true
mkdir -p "$DEST"
cp -Rf "$OUT/." "$DEST/"

echo "Installed agent-team $VERSION for Antigravity at $DEST"
echo "  agents: $(ls "$DEST/agents" | wc -l | tr -d ' ')  skills: $(ls "$DEST/skills" | wc -l | tr -d ' ')"
echo "Restart Antigravity to load it."
