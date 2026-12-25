---
name: quality-gates
description: Run typecheck, lint, test, build, and the project static-analysis or SonarQube gate as a sequential blocking chain where a failure stops the line. Use before marking work complete, before committing, and during review.
when_to_use: Before any commit, before reporting a task done, or when asked to verify a change is safe. Do NOT use as a substitute for actually running the app.
---

# Quality gates

Gates run **in order**, and a failure **stops the line**. Do not run the next
gate, do not "fix it later", do not mark the task complete.

```
typecheck  →  lint  →  dependency audit  →  test  →  build  →  static analysis
```

The order is deliberate: each gate is cheaper and more localised than the next,
so failures surface with the clearest possible message.

A project with an eval suite adds one more link at the end - it is slower than
the static analysis and it costs money per run, so it is opt-in and it is
**absent** rather than passed when it did not run. Its threshold has to be
declared before the run, against a pinned model version, or it is not a gate.

A **SAST gate** (semgrep) runs alongside the chain the same way the secret scan
does - stack-independent, over the working tree, with a project `.semgrep.yml`
winning over the registry ruleset. No semgrep on PATH, or rules it cannot
fetch, is **absent**. A finding is fixed or suppressed on the one line with a
`nosemgrep` comment and a reason, never by disabling the rule repo-wide.
`AGENT_TEAM_SKIP_SAST=1` opts out.

A **brand & trade-dress sweep** (`scripts/sweep.py`) runs automatically when
`docs/brand.json`, `replica/brand.json`, or a `"sweep"` block in
`.agent-team.json` exists. It scans source files, filenames, and directory names
for forbidden competitor names (including compound identifiers like
`CalendlyEmbed`), domains, and signature hex colours (including 3-digit
shorthand), skipping `docs/` and `replica/` planning directories. Any hit exits
`1` and blocks the line. `AGENT_TEAM_SKIP_SWEEP=1` opts out.

A **feature parity gate** (`scripts/parity.py`) runs automatically when
`docs/features.csv` or `replica/features.csv` exists. It computes the weighted
feature parity score (`must`=3, `should`=2, `could`=1; `yes`=1.0, `partial`=0.5,
`no`=0.0; `skip` and `original=no` excluded and listed separately) and blocks
when any `must` feature is not yet `yes` (`--require-must-haves`) or when the
score falls below `AGENT_TEAM_PARITY_MIN`. `AGENT_TEAM_SKIP_PARITY=1` opts out.

A **task & checklist sync gate** (`scripts/task_sync.py`) runs automatically when
`docs/tasks.md` or `docs/plan.md` exists, blocking completion if any `- [ ]`
checkbox was left unticked. `AGENT_TEAM_SKIP_TASK_SYNC=1` opts out.

A **docs SSOT & code zero-garbage gate** (`scripts/garbage_sweep.py --strict`)
runs automatically to block: (1) competing phase-suffixed doc variants in `docs/`
(`brief-*.md`, `prd-*.md`, `architecture-*.md`, `plan-*.md` — use
`garbage_sweep.py . --archive-stale-docs` to move superseded docs to
`docs/archive/`), and (2) code garbage left behind during iterative bug fixing
(unused imports, backup symbols ending in `_old`/`_v2`/`_backup`/`_temp`/`_legacy`,
and multi-line commented-out code blocks). `AGENT_TEAM_SKIP_GARBAGE_SWEEP=1` opts out.

A **secret scan** runs alongside the chain rather than inside it: it is
stack-independent, so it applies to every project including one with no gates at
all. It scans the working tree, not the history — a hit in the history is a
rotation decision for the user, not a task to block. No scanner on PATH means
**absent**. A hit is never cleared by deleting the line: a committed secret is a
leaked secret and the credential has to be rotated. See `security-discipline`.

The **dependency audit** gate is not part of the static analysis gate and is not
covered by it. Sonar and its equivalents analyse the code in this repository;
they do not know that a package you depend on has a published CVE. The command
per stack, and what to do with a finding that has no fix, are in
`security-discipline` → `references/supply-chain.md`. With no lockfile, or with
the tool not installed, the gate is **absent** — never passed.

The **static analysis** gate runs only where the project has configured it — a SonarQube /
SonarCloud gate, or an equivalent analyser. It is judged on **new code**, and
its thresholds, the forbidden ways to pass it, and the rules that fail most
often are in `references/sonarqube.md`. If the project has no such analysis
configured, the gate is **absent**, not passed.

## Discover the real commands

Never guess. Read the project's own definitions, in this order:

1. `package.json` scripts / `Makefile` / `justfile` / `Taskfile.yml`
2. `pyproject.toml`, `Cargo.toml`, `go.mod`, `pubspec.yaml`, `*.sln` / `*.csproj`
3. An `audit` or `security` script the project already defines — for the
   dependency audit gate
4. `sonar-project.properties`, `sonar.projectKey` in a build file, or a Sonar
   step in CI — for the static analysis gate
5. CI config — `.github/workflows/*.yml` is the most reliable source, because it
   is what actually gates merges

Some stacks fold steps together. In C# the build *is* the typecheck, and lint
only exists if analyzers are set to error - so a .NET project with three gates
is complete, not missing two. Do not invent the missing rows.

In a repository this team does not fully own, run the gates of the **owned**
surface only, and declare them explicitly in `.agent-team.json` with the
directory in the command. A red gate outside the scope is neither your failure
nor your pass - report it as pre-existing and out of scope. See
`context-discipline` → `references/scope.md`.

If the project defines no gate for a step, **say the gate is absent**. Do not
substitute your own command and report a pass; an invented `tsc --noEmit` on a
project with no TypeScript config proves nothing.

## When the change is high-risk

The chain above proves the code satisfies its own tests. It does not prove the
tests assert enough — a green suite an agent wrote alongside the code it
tests tends to pass by construction, not by scrutiny. For a change whose risk
is elevated — the risk-scaling table in `references/gauntlet.md` is the
canonical list of what counts — run that escalation catalog on top of the
standard chain, regardless of how small the diff looks. Everything else stays
at the standard chain.

## Reading results

A gate passes only on a clean exit code. Specifically:

- **Non-zero exit is a failure**, even if the output looks like warnings.
- **The probe exception never applies to a gate.** `tool-discipline` allows
  `; true` or `; $global:LASTEXITCODE = 0` on a read-only look only.
- **"0 tests ran" is a failure**, not a pass. Test discovery is broken.
- **Pre-existing failures are still failures.** If a test was already red before
  your change, say so explicitly and separate it from failures you introduced —
  but do not treat the suite as green.
- **Flaky tests**: re-run once. If it flips, report it as flaky with both
  outputs. Do not re-run until it passes and call that a pass.
- **Non-deterministic output** is the exception to that rule. Where a gate
  exercises a model call, variation is expected behaviour rather than a broken
  test, and the result is a pass **rate** over n runs against a threshold - see
  `ai-engineering` → `references/evals.md`. The rule still applies to every
  deterministic test in the same suite.

## A cached pass

The dependency audit is the only gate that makes a network call, and its answer
cannot change while its input has not. It is therefore cached against a
fingerprint of the project's manifests and lockfiles, and reported as **CACHED**
rather than re-run - a real result, not a skipped one.

Three rules keep that honest:

- Only a **pass** is ever cached. A failing or absent audit is never recorded,
  so the next run tries again rather than inheriting a verdict nobody reached.
- Any change to a manifest or lockfile invalidates it. Adding a dependency
  always re-runs the audit, which is the case the gate exists for.
- `govulncheck` is never cached. It reports only what the code can *reach*, so
  its answer changes when the code changes, not only when `go.sum` does.
- **It expires after 24 hours.** An advisory database gains entries against
  dependencies nobody has touched, so an unchanged lockfile is only a good
  answer for a while. `AGENT_TEAM_AUDIT_TTL_HOURS` sets the window.
- Each audit tool has its own cache entry. A repository with both a `.csproj`
  and a `package.json` runs both gates; one cannot report the other's pass.

A **prose-only change** - every path in it a `.md`, a `docs/` file, a `LICENSE` -
skips the chain entirely, because a typecheck and a test suite have nothing to
say about a paragraph. The secret scan still runs: a credential pasted into a
README example is doc-only by definition, and is one of the commonest ways one
gets committed.

`AGENT_TEAM_FORCE_AUDIT=1` ignores the cache. Reach for it before a release,
where you want today's advisories rather than the ones current at the last
dependency change.

## On failure

Stop. Report the failing gate, the command, and the **actual output** — not a
paraphrase. Then route to `debugger` for root-cause analysis.

Do not:
- weaken an assertion to make a test pass
- add `// @ts-ignore`, `# type: ignore`, an eslint-disable, or `// NOSONAR` to
  clear a gate
- raise `--audit-level`, add an `--ignore-vuln`, or exclude an advisory to clear
  the dependency audit
- delete a flagged line, or add a `.gitleaksignore` entry with no comment, to
  clear the secret scan
- mark a Sonar issue "won't fix" or a security hotspot "safe", or exclude a path
  from analysis or coverage, to move a number
- delete or skip a failing test
- widen a type to `any` to satisfy typecheck

Each of these converts a real signal into a hidden defect. If a suppression is
genuinely correct, it needs a comment explaining why and the user's agreement.

## Atomic commits

Commit only with every gate green. One logical change per commit. A commit that
mixes a refactor with a behaviour change cannot be reverted safely.

Message: what changed and why, not how. The diff already shows how.

**No tool attribution in the message.** Do not add a `Co-Authored-By` trailer
naming an AI or its vendor, a "generated with" line, or an emoji badge - not in
a commit, not in a tag, not in a PR body, in any repository this team works in.
The harness adds one by default at message-composition time; this convention
overrides that default everywhere, not only in the plugin's own repo.

The hook kernel (`scripts/hook.sh`) enforces it: a `git commit`, `git tag` or
PR-creating command carrying attribution is blocked before it runs.

The reason is not modesty. A commit's authorship line is a statement about who
is accountable for the change, and the answer is the person who reviewed it and
pressed the button, not the tool that typed it. A trailer that says otherwise
spreads the accountability across something that cannot hold it.

If the user asks for the attribution, add it - run that one command with
`AGENT_TEAM_ALLOW_ATTRIBUTION=1` so the guard stands aside. This is a default,
not a rule about what they are allowed to want.

## Reporting

Give the user a plain table:

| Gate | Command | Result |
|---|---|---|
| typecheck | `pnpm typecheck` | PASS |
| lint | `pnpm lint` | PASS |
| secret scan | `gitleaks dir .` | PASS |
| dependency audit | `pnpm audit --audit-level high` | CACHED — lockfile unchanged |
| test | `pnpm test` | **FAIL** — 2 of 47 |
| build | `pnpm build` | not run (blocked) |
| static analysis | `sonar-scanner` | not run (blocked) |

Never report a gate as passing that you did not run. "Not run" is a legitimate
and useful result; a fabricated pass is not.

## File length

No source file over **800 lines**. It is not a gate in the chain above - no
tool fails on it - but the reviewer blocks on it, and the `file-length-guard`
hook tells the writer the moment a file crosses the line.

The limit is about responsibility, not arithmetic: a file that long is holding
more than one concern, and it is also the file a fresh context cannot read
without paying for all of it. Split by cohesive cluster - a type family, a
handler group, a helper set - never by cutting at line 800. Generated files
(lockfiles, bundles, snapshots) are exempt; a deliberate exemption for anything
else belongs in the plan, named, with the reason. Override the threshold with
`AGENT_TEAM_MAX_FILE_LINES`.
