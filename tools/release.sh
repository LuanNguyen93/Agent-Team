#!/usr/bin/env bash
# Turn the pending change fragments in changes/ into one plugin version bump.
# The fragment format is described in changes/README.md.
#
# Usage: tools/release.sh [--repo <path>] [--dry-run]
#
# Exit: 0  released, or nothing to release
#       1  a fragment or the manifest is unusable; nothing was changed
#       2  bad arguments
#
# It edits the working tree only: it never commits, tags or pushes.

set -u

die() { echo "release.sh: $1" >&2; exit "${2:-1}"; }

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DRY_RUN=0
while [ $# -gt 0 ]; do
  case "$1" in
    --repo) [ $# -ge 2 ] || die "--repo needs a path" 2; REPO="$2"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown argument: $1" 2 ;;
  esac
done

MANIFEST="$REPO/plugins/agent-team/.claude-plugin/plugin.json"
[ -f "$MANIFEST" ] || die "no plugin manifest at $MANIFEST"

FRAGMENTS=()
for f in "$REPO"/changes/*.md; do
  [ -f "$f" ] && [ "${f##*/}" != "README.md" ] && FRAGMENTS+=("$f")
done
if [ "${#FRAGMENTS[@]}" -eq 0 ]; then
  echo "nothing to release"
  exit 0
fi

level_of() { # fragment: prints 1 patch, 2 minor, 3 major; fails on a bad first line
  case "$(head -n 1 "$1" | tr -d '\r')" in
    "bump: patch") echo 1 ;;
    "bump: minor") echo 2 ;;
    "bump: major") echo 3 ;;
    *) return 1 ;;
  esac
}
summary_of() { tail -n +2 "$1" | tr -d '\r' | grep '[^[:space:]]'; } # fails when empty

# Every fragment is checked before anything is written.
LEVEL=0
INVALID=0
NOTES=""
for f in "${FRAGMENTS[@]}"; do
  name="changes/${f##*/}"
  if ! level="$(level_of "$f")"; then
    echo "release.sh: $name: line 1 must be 'bump: patch', 'bump: minor' or 'bump: major'" >&2
    INVALID=1
  elif ! summary="$(summary_of "$f")"; then
    echo "release.sh: $name: no summary after line 1" >&2
    INVALID=1
  else
    [ "$level" -gt "$LEVEL" ] && LEVEL="$level"
    slug="${f##*/}"
    NOTES="$NOTES
- ${slug%.md}: $(printf '%s\n' "$summary" | sed '2,$s/^/  /')"
  fi
done
[ "$INVALID" -eq 0 ] || exit 1

CURRENT="$(sed -n -E 's/^[[:space:]]*"version"[[:space:]]*:[[:space:]]*"([^"]*)".*/\1/p' "$MANIFEST" | head -n 1)"
NUM='(0|[1-9][0-9]*)'
printf '%s\n' "$CURRENT" | grep -qE "^$NUM\.$NUM\.$NUM\$" \
  || die "version '$CURRENT' in $MANIFEST is not MAJOR.MINOR.PATCH"
IFS=. read -r major minor patch <<<"$CURRENT"
case "$LEVEL" in
  3) NEXT="$((major + 1)).0.0" ;;
  2) NEXT="$major.$((minor + 1)).0" ;;
  *) NEXT="$major.$minor.$((patch + 1))" ;;
esac

if [ "$DRY_RUN" -eq 1 ]; then
  printf 'would release %s -> %s%s\n' "$CURRENT" "$NEXT" "$NOTES"
  exit 0
fi

# node, not sed -i: it rewrites the one value and leaves every other byte, line
# endings and a missing final newline included, the same on every platform.
command -v node >/dev/null 2>&1 || die "node is required to rewrite the manifest"
node -e '
const fs = require("fs");
const [file, next] = process.argv.slice(1);
const text = fs.readFileSync(file, "latin1");
const line = /^([ \t]*"version"[ \t]*:[ \t]*")[^"]*"/m;
if (!line.test(text)) process.exit(1);
fs.writeFileSync(file, text.replace(line, (_, head) => head + next + "\""), "latin1");
' "$MANIFEST" "$NEXT" || die "could not rewrite the version in $MANIFEST"

rm -f -- "${FRAGMENTS[@]}" || die "could not delete the released fragments"
printf 'released %s -> %s%s\n' "$CURRENT" "$NEXT" "$NOTES"
