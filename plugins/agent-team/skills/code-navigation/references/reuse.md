# Reuse: the shared record and where to look

## The `shared` record

An optional key in `.agent-team.json`: where this project keeps what it shares.

```json
{
  "shared": [
    { "path": "web/src/components/ui/", "holds": "buttons, inputs, pickers, sheet header" },
    { "path": "api/internal/validate/", "holds": "id and request checks" }
  ]
}
```

- `path`: a file or directory, relative to the repository root. No globs.
- `holds`: one line naming the kinds of thing found there. It is not a list of
  symbols: such a list is wrong after the next rename.

An entry is a pointer. Read the code it points at before you decide.

## Reading it

- **Absent means unknown**, not "nothing is shared". Never block on it: search
  anyway. `Suggested shared entry:` with a path and its `holds` line goes in
  the implementer's or debugger's report.
- **Agents do not edit the record.** A person decides what goes in it.
- **A listed path that does not exist** is stale: ignore it and report it.
- **A listed path outside `scope.owns`** may be imported, not edited. Use it as
  it is when that fully does the job. If it needs extending, do not copy it and
  do not work around it: build what does not depend on it, stop on that part,
  and hand it back in your report, naming the extension needed.
- **A linked worktree without `.agent-team.json`**: read the one in the main
  checkout, the first entry of `git worktree list`.

## Where to look, by kind

Take the rows for what your code does, inline code included: a raw `<input>`
typed into an existing screen is a component search.

| Kind | Usual homes | Search for |
|---|---|---|
| Components | `components/`, `ui/`, a design-system or workspace package, `components.json`, `lib/widgets` | the job and its other names (picker, select, combobox); the element or role you were about to write |
| Hooks and composables | `hooks/`, `composables/` | `use` plus the job; the state or effect logic itself (debounce, pagination, subscription) |
| Helpers | `lib/`, `utils/`, `common/`, `core/`, `pkg/`, `internal/` | the verb and its synonyms (clean, normalise, sanitise); a mapping or formatting step; the standard-library call you were about to make |
| API clients | `api/`, `client/`, `services/`, a generated SDK | the endpoint path, the base URL, imports of the HTTP library |
| Validation and error patterns | validators, schemas, middleware, error types | the field name, the error code or status, how a sibling handler rejects the same input |
| Tokens and theme | theme files, Tailwind config, CSS custom properties, a token file, `DESIGN.md` | the raw value you were about to type (a colour, a spacing) and the role it plays |
| Naming and folders | two or three sibling features | where each puts the same kind of file and how it names it |

A search that found nothing has not proved there is nothing. Put the terms and
the scope in the `Reuse:` row so the next reader can judge them.
