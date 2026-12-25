---
name: tool-discipline
description: Avoid the tool calls that fail for predictable reasons - long heredocs, read-only probes that exit non-zero, stale edits, unloaded tool schemas, and a PowerShell pipe that loses a test result. Use whenever running shell commands or editing files.
when_to_use: Before and during any session that runs Bash or PowerShell, searches, or edits files, and after any tool call comes back as an error. Do NOT use to judge whether a gate passed - that is quality-gates.
---

# Tool discipline

A failed call costs a turn, and a retry of the same call costs another.

## Before the call

- **Large files.** A Bash heredoc fails above roughly 7,000 bytes on Windows
  (cause inferred). Above about 6,000 bytes, write the file with the Write tool, then run it.
- **Probes.** A read-only look whose last command can exit non-zero by design
  (`ls` of a maybe-missing path, `grep` with no match, `cmp`, `diff`) marks the
  whole call as an error. In Bash, end it with `; true` or use
  `if ...; then ...; fi`; in PowerShell, end it with `; $global:LASTEXITCODE = 0`.
  The ending hides the error flag, not the error: still read the output, and
  any error other than "not found / no match / differs" is real.
- **Never on a check.** Do not add `|| true`, `; true` or
  `; $global:LASTEXITCODE = 0` to a typecheck, lint, test, build, audit,
  scanner, or any command whose exit code you will report.
- **Test runners.** jest and vitest start about one worker per core; one uncapped
  run on a 28-core machine had 27 workers using about 12 GB. Cap them with `--maxWorkers=N`
  (npm: `npm test -- --maxWorkers=N`; pnpm and yarn take no `--`), or set `maxWorkers`
  in the config. Never answer with a larger `--max-old-space-size`.
- **Edits.** Read before Edit or Write, and read again after a script, formatter
  or generator rewrote the file. A fresh subagent has read nothing.
- **Parameters.** Load a deferred tool's schema with ToolSearch before calling
  it. Do not nest braces in a Grep glob.
- **Waiting.** No `sleep N; cat <output>`. Use run_in_background or Monitor.
- **PowerShell.** Never pipe a test runner into `Select-Object -First N`
  (alias `select`): it exits 255 and the result is lost. Redirect to a file,
  record `$LASTEXITCODE`, then read the file. `-Last` is safe.

## After an error

Change something before calling again. A probe that only found nothing is no
reason to retry. A cut pipe (`ps-pipe-cut`) is not that: there is NO result, so
run it again without the cut before reporting anything. A red check, including
the red step of TDD, is the result rather than a mistake.

Each class, what it looks like and what to do instead:
`references/shell-calls.md`. The same ids in machine-readable form, for hooks:
`references/failure-classes.tsv`.
