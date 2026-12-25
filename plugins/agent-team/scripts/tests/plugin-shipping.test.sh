#!/usr/bin/env bash
# Guards the gap between "it is in the repo" and "it is in the plugin that is
# actually running".
#
# The bug this exists for: three skills - ai-engineering, context-discipline and
# security-discipline - were added to the tree without bumping plugin.json.
# The installer saw 0.2.1 already installed, never refreshed its cache, and for
# months every agent ran against a 15-skill plugin while every agent file told
# it to load 18. `claude plugin validate` passes throughout, because nothing it
# checks is wrong.
#
# Plain POSIX-ish, no bats and no jq, per CLAUDE.md.

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
REPO_ROOT="$(cd "$PLUGIN_ROOT/../.." && pwd)"
MANIFEST="$PLUGIN_ROOT/.claude-plugin/plugin.json"

PASS=0
FAIL=0
ok()   { PASS=$((PASS+1)); printf '  ok   %s\n' "$1"; }
nope() { FAIL=$((FAIL+1)); printf '  FAIL %s\n     %s\n' "$1" "$2"; }

# --- 0. the hook kernel ships, built from the source beside it --------------
#
# hooks.json has no fallback: without current binaries every guard is off, and
# binaries added later under an installed version reach nobody (ADR-0009).
t="hook kernel binaries are present and match their source"
if OUT="$(bash "$PLUGIN_ROOT/tui/check-binaries.sh" --tui-root "$PLUGIN_ROOT/kernel" --bin-name agent-team-hook 2>&1)"; then
  case "$OUT" in SKIPPED*) echo "  skip  $t ($OUT)" ;; *) ok "$t" ;; esac
else
  nope "$t" "$OUT
     Push the change to a kernel-release/** branch to have CI build them."
fi

if ! command -v node >/dev/null 2>&1; then
  echo "node not available - skipping the remaining plugin shipping tests"
  printf '\n%s passed, %s failed\n' "$PASS" "$FAIL"
  [ "$FAIL" -eq 0 ]
  exit
fi

# --- 1. every skill an agent names must exist on disk -----------------------
#
# An agent that is told to load a skill which is not there does not fail loudly;
# it just proceeds without the doctrine.
MISSING="$(node -e '
const fs=require("fs"), path=require("path");
const root=process.argv[1];
const read=(p)=>fs.readFileSync(p,"utf8").split("\r\n").join("\n");
const flat=(s)=>s.replace(/\s+/g," ");
const out=[];
for (const f of fs.readdirSync(path.join(root,"agents"))) {
  const body=read(path.join(root,"agents",f));
  const m=body.match(/^skills:\n((?:\s+- .+\n)+)/m);
  const declared=m?m[1].trim().split("\n").map(s=>s.replace(/^\s*-\s*/,"").trim()):[];
  // Skills named inside the paragraph that mentions the Skill tool. The phrase
  // wraps across lines in several agents, so the paragraph is flattened first.
  const para=body.split(/\n\s*\n/).map(flat).filter(p=>/Skill tool/.test(p)).join(" ");
  const named=[...para.matchAll(/`([a-z0-9-]+)`/g)].map(x=>x[1])
    .filter(n=>fs.existsSync(path.join(root,"skills",n,"SKILL.md")));
  for (const s of new Set([...declared, ...named])) {
    if (!fs.existsSync(path.join(root,"skills",s,"SKILL.md"))) out.push(f+" -> "+s+" (no such skill)");
  }
  // A skill Step 0 loads but frontmatter does not declare is the mirror bug:
  // the harness has been seen injecting the frontmatter list directly, so the
  // two have to agree or the doctrine arrives on one path and not the other.
  for (const s of new Set(named)) {
    if (!declared.includes(s)) out.push(f+" -> "+s+" (loaded at Step 0, not declared in frontmatter)");
  }
}
console.log(out.join("\n"));
' "$PLUGIN_ROOT")"

t="frontmatter and Step 0 name the same skills, and all of them exist"
[ -z "$MISSING" ] && ok "$t" || nope "$t" "$MISSING"

# --- 2. every skill on disk is reachable somehow ----------------------------
#
# A skill nothing can reach is dead weight that still ships. There are two ways
# to be reachable: an agent or command names it, or it declares `paths:` and the
# harness activates it on a file match. A skill with neither is unreachable.
ORPHANS="$(node -e '
const fs=require("fs"), path=require("path");
const root=process.argv[1];
const read=(p)=>fs.readFileSync(p,"utf8").split("\r\n").join("\n");
const dirFiles=(d)=>fs.existsSync(path.join(root,d))
  ? fs.readdirSync(path.join(root,d)).map(f=>read(path.join(root,d,f))).join("\n") : "";
const all=dirFiles("agents")+"\n"+dirFiles("commands");
const orphans=fs.readdirSync(path.join(root,"skills")).filter((s)=>{
  if (all.includes(s)) return false;
  const fm=(read(path.join(root,"skills",s,"SKILL.md")).split("---")[1])||"";
  return !/^paths:/m.test(fm);   // path-activated skills need no referrer
});
console.log(orphans.join("\n"));
' "$PLUGIN_ROOT")"

t="no skill ships without something referencing it"
[ -z "$ORPHANS" ] && ok "$t" || nope "$t" "orphaned: $ORPHANS"

# --- 3. plugin content changed since the last version bump must be released ---
#
# This is the one that would have caught the original bug. An installer keys off
# the version; content that ships under an already-installed version is content
# nobody receives. A pull request does not edit the version itself (every open
# one would conflict on that line): it adds a fragment in changes/, and
# tools/release.sh turns the fragments into one bump on main.

# The files under plugins/agent-team that an installer ships, from a name list.
shipped() { grep -v '.claude-plugin/plugin.json' | grep -v '/tests/'; }
fragments() { grep -E '^changes/[^/.][^/]*\.md$' | grep -vx 'changes/README.md'; }
version_at() { # commit: the plugin version there, or nothing
  git -C "$REPO_ROOT" show "$1:plugins/agent-team/.claude-plugin/plugin.json" 2>/dev/null \
    | node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>{try{console.log(JSON.parse(s).version)}catch(e){console.log("")}})'
}

if ! command -v git >/dev/null 2>&1 || ! git -C "$REPO_ROOT" rev-parse --git-dir >/dev/null 2>&1; then
  echo "  skip  version-bump check (not a git repo)"
else
  VERSION_NOW="$(node -e 'console.log(require(process.argv[1]).version)' "$MANIFEST")"

  # The commit that last changed the manifest, and the version it carried there.
  LAST_MANIFEST_COMMIT="$(git -C "$REPO_ROOT" log -1 --format=%H -- "$MANIFEST" 2>/dev/null)"

  if [ -z "$LAST_MANIFEST_COMMIT" ]; then
    echo "  skip  version-bump check (manifest not committed yet)"
  else
    VERSION_THEN="$(version_at "$LAST_MANIFEST_COMMIT")"

    # Plugin content committed after that point, and uncommitted plugin content,
    # which is about to be in the same boat.
    CHANGED="$(git -C "$REPO_ROOT" diff --name-only "$LAST_MANIFEST_COMMIT" HEAD -- \
      plugins/agent-team 2>/dev/null | shipped | head -20)"
    UNCOMMITTED="$(git -C "$REPO_ROOT" status --porcelain -- plugins/agent-team 2>/dev/null \
      | sed 's/^...//' | shipped | head -20)"

    # What this branch itself adds is measured from where it left origin/main.
    # Without that base only the working tree can be attributed to it.
    BASE="$(git -C "$REPO_ROOT" merge-base origin/main HEAD 2>/dev/null)"
    SINCE="${BASE:-HEAD}"
    UNCHECKED=""
    [ -n "$BASE" ] || UNCHECKED=" (no origin/main: base not checked)"
    branch_files() { # path, extra diff options...
      local path="$1"; shift
      { git -C "$REPO_ROOT" -c core.quotePath=false diff --name-only --no-renames "$@" "$SINCE" -- "$path"
        git -C "$REPO_ROOT" -c core.quotePath=false ls-files --others --exclude-standard -- "$path"
      } 2>/dev/null
    }
    ADDED="$(branch_files changes --diff-filter=A | fragments)"
    OWN="$(branch_files plugins/agent-team | shipped)"
    VERSION_BASE="$(version_at "$SINCE")"

    PENDING="$(cd "$REPO_ROOT" && ls changes/*.md 2>/dev/null | fragments)"
    INVALID=""
    if [ -n "$PENDING" ]; then
      # The release script owns the format, so the two cannot disagree.
      if [ -f "$REPO_ROOT/tools/release.sh" ]; then
        REPORT="$(bash "$REPO_ROOT/tools/release.sh" --repo "$REPO_ROOT" --dry-run 2>&1)" || INVALID="$REPORT"
      else
        INVALID="tools/release.sh is absent, so the fragments in changes/ cannot be checked"
      fi
      echo "  info  $(printf '%s\n' "$PENDING" | wc -l | tr -d ' ') unreleased change(s)"
    fi

    t="plugin content changed since the last bump is released or has a change fragment"
    if [ -n "$INVALID" ]; then
      nope "$t" "$INVALID"
    elif [ -n "$ADDED" ] && [ -n "$VERSION_BASE" ] && [ "$VERSION_NOW" != "$VERSION_BASE" ]; then
      nope "$t" "the version changed ($VERSION_BASE -> $VERSION_NOW) and a fragment was added: pick one$UNCHECKED
$(printf '%s\n' "$ADDED" | sed 's/^/       /')"
    elif [ -z "$CHANGED" ] && [ -z "$UNCOMMITTED" ]; then
      ok "$t (no content change since $VERSION_THEN)$UNCHECKED"
    elif [ "$VERSION_NOW" != "$VERSION_THEN" ]; then
      ok "$t ($VERSION_THEN -> $VERSION_NOW)$UNCHECKED"
    elif [ -n "$ADDED" ] || { [ -z "$BASE" ] && [ -n "$PENDING" ]; }; then
      ok "$t (fragment present)$UNCHECKED"
    elif [ -z "$OWN" ] && [ -n "$PENDING" ]; then
      # Between a merge and its release, main carries content and fragment both.
      ok "$t (nothing new here; the base's fragments await release)"
    else
      nope "$t" "version is still $VERSION_NOW but this changed since the bump$UNCHECKED:
$(printf '%s\n%s' "$CHANGED" "$UNCOMMITTED" | sed '/^$/d' | sed 's/^/       /')
     An installer keys off the version. Add changes/<slug>.md describing the
     change (format: changes/README.md); do not edit the version."
    fi
  fi
fi

# --- 4. handoff-contract's SKILL.md stays small enough to survive a subagent's
# own context budget, since every agent in the team loads it -----------------
HANDOFF_SKILL="$PLUGIN_ROOT/skills/handoff-contract/SKILL.md"
t="handoff-contract/SKILL.md is 2000 bytes or under"
if [ -f "$HANDOFF_SKILL" ]; then
  SIZE="$(wc -c < "$HANDOFF_SKILL" | tr -d ' ')"
  [ "$SIZE" -le 2000 ] && ok "$t ($SIZE bytes)" || nope "$t" "$SIZE bytes, over the 2000 budget"
else
  nope "$t" "file not found at $HANDOFF_SKILL"
fi

printf '\n%s passed, %s failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
