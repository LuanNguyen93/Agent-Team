---
description: Detect this project's stack and gate commands, then write .agent-team.json so the gates run correctly.
---

Set up the agent team for this project.

1. **Detect the stack.** Read `package.json`, `pyproject.toml`, `go.mod`,
   `Cargo.toml`, `pubspec.yaml`, `*.sln` / `*.csproj`, and the lockfile that
   indicates the package manager. A repository can have more than one - a
   `backend/` and a `web/` are two stacks, not one. Also determine whether each
   owned surface has a UI (React, Vue, Flutter, native UI code) versus being a
   pure API, service, CLI, or library.
2. **Establish scope.** If the repository has more than one surface, ask which
   one this team owns before going further:

   > This repo has `src/Api` (C#) and `web` (React). Which does this team own?
   > I will scope searches, gates and review to that.

   Skip the question on a single-surface repository. The scope rules are in the
   `context-discipline` skill.
3. **Find the real gate commands** for the owned surface. Check the project's
   scripts, `Makefile`, and especially `.github/workflows/*.yml` - CI is the
   most reliable source, because it is what actually gates merges.
4. **Verify each command runs** before writing it down. A gate command that does
   not exist is worse than no gate, because it will be reported as a pass.
5. **Propose `shared` entries**: where this project keeps what it shares, so
   agents use it instead of writing a second copy. The schema and the reading
   rules are in the `code-navigation` skill, `references/reuse.md`.

   | Stack | Look for |
   |---|---|
   | JS/TS | `tsconfig` path aliases, workspaces, `components.json`, `components/ui`, `hooks`, `lib`, an API client, theme, Tailwind and token files |
   | Python | `common` / `shared` / `core` / `utils` packages, workspace members |
   | Go | `internal/*`, `pkg/*` |
   | .NET | projects referenced by two or more projects |
   | Flutter | `lib/widgets`, `core`, `shared`, `theme`, local path packages |
   | Rust | crates or modules used by two or more others |

   Do not guess. A proposed path must:

   - exist,
   - be inside `scope.owns` or `scope.reads` (no restriction when no scope is
     declared),
   - not be generated or vendored,
   - and be either a declared alias or package, or imported by two or more
     features.

   A folder name alone is not evidence. Show each proposal with its evidence
   (the alias, the package declaration, or the importing features) and write
   only the entries the person confirms. When there are none, omit the `shared`
   key. On a re-run, keep the existing entries and flag any whose path no longer
   exists.
6. **Write `.agent-team.json`** in the project root:

```json
{
  "scope": {
    "owns": ["web/**"],
    "reads": ["src/Api/**"],
    "excludes": ["src/Domain/**"]
  },
  "surfaces": { "ui": true, "minWidth": 320 },
  "integrationBranch": "uat",
  "gates": ["cd web && npm run typecheck", "cd web && npm test"],
  "shared": [
    { "path": "web/src/components/ui/", "holds": "buttons, inputs, dialogs" },
    { "path": "web/src/api/", "holds": "typed client for the server endpoints" }
  ]
}
```

`surfaces.ui` records whether the owned scope has a user-facing UI;
`session-routing.sh` reads it to tell the session which UI-only agents and
skills are out of play. Set it explicitly, because an absent key is read as
"unknown", not "no UI". A scope without a UI writes `{ "ui": false }`.

`surfaces.minWidth` is the narrowest width the UI must hold, in CSS px or dp
(`ui-layout`); leave it out without a UI. Take it from the project's own tests or
design, such as the smallest viewport a layout test uses; when nothing says,
write 320.

`integrationBranch` is the branch work starts from and pull requests target.
Set it only when that is not `develop` or the remote default branch; `worktree.sh`
and `pr-create` both read it.

Order gates cheapest-and-most-localised first, so failures read clearly. In a
monorepo, put the directory in the command (`cd backend && dotnet test`) -
otherwise discovery walks the root and runs the other team's suite.

Declared gates are the **only** gates that run. If you declare them, declare all
of them.

7. **Check for a matching stack profile** in the plugin's `stacks/` directory and
   report whether one applies.

If a category has no command in this project, leave it out rather than inventing
one. Report what you found, what you verified, and what is missing.
