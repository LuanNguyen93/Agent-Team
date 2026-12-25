# Tool calls that fail for avoidable reasons

One section per class in `failure-classes.tsv`, which carries the same ids with
the matching rule and a one-line remedy. The counts come from 927 transcripts:
17,297 tool calls, 546 errors.

The `real` column says what an error flag means:

| `real` | Meaning | What to do |
|---|---|---|
| `yes` | the call was wrong, or something really failed | fix the call or the cause before calling again; the same call fails the same way |
| `no` | the exit code alone is not evidence of failure | read the output and stderr: with no error there, use the output and do not retry; with one, treat it as `yes` |
| `expected` | a typecheck, lint, test, build, audit or scanner exited non-zero | that is the result, including the red step of TDD: read it and fix the cause |

The hook speaks only for a `yes` class, and never for `unknown`. A `no` or
`expected` failure is counted and nothing is said, so judging it is your job:
read the output.

### heredoc-truncated

**Looks like:** `unexpected EOF while looking for matching` from a Bash command
that contains a heredoc.

**Why:** on Windows such a command fails above roughly 7,000 bytes: 47 failures,
and none in about 1,170 commands below that size. The likely cause is that the
command line is cut off before the closing marker (inferred, not reproduced).

**Instead:** above about 6,000 bytes, write the script with the Write tool, then
run it. Write file content with the Write tool too. In a short command the same
message is an ordinary quoting error: fix the quote. Never retry it unchanged.

### edit-stale

**Looks like:** `File has not been read yet`, or a message that the file changed
since it was read.

**Why:** Edit and Write need a current read. A fresh subagent has read nothing,
and a script, formatter or code generator that rewrites a file makes an earlier
read stale.

**Instead:** Read before Edit or Write. Read again after anything else rewrote
the file (a python or sed script, a formatter, codegen).

### ps-pipe-cut

**Looks like:** exit code 255 from a PowerShell command that pipes a test runner
into `Select-Object -First N`, also spelled with the alias `select -First N` or in
lowercase.

**Why:** `-First` closes the pipe early and the runner dies writing to it. This
was 29 of 30 exit-255s. There is NO result: the test run was cut off.

**Instead:** run it again without the cut before you report anything about it:
redirect to a file, record the exit code, then read the file. A 255 that
something else in the command raised (`ssh`, for one) is a real error.

```powershell
npm test > test.log
$code = $LASTEXITCODE
Get-Content test.log -Tail 40
exit $code
```

`Select-Object -Last N` is safe: it reads the whole stream.

### tool-params

**Looks like:** `InputValidationError`, often naming a missing or unexpected
parameter.

**Why:** a deferred tool was called without its schema (16 Monitor calls lacked
a required parameter), or a parameter name was guessed.

**Instead:** load a deferred tool's schema with ToolSearch before calling it.
Use the declared names: Read takes `file_path`, not `path`.

The row matches only the non-shell tools it lists: a test run in a shell can
print an application exception of the same name.

### glob-brace

**Looks like:** `nested alternate groups are not allowed` from Grep.

**Why:** a brace group inside a brace group, such as `{a/*.{ts,tsx},b}`.

**Instead:** one search per pattern, or a single flat list such as `*.{ts,tsx}`.

### blocked-wait

**Looks like:** `Blocked: sleep ...` or `Blocked: Start-Sleep ...`.

**Why:** `sleep N; cat <output>` waits a guessed time and is refused.

**Instead:** start the command with run_in_background and wait for the
notification, or use Monitor with an until-loop.

### probe-exit

**Looks like:** a read-only look marked Error.

**Why:** the last command of a read-only look can exit non-zero by design: `ls`
of a path that may be missing, `grep` with no match, `cmp` or `diff` of files
that differ, a false `test` or `[`, or `which` and `command -v` finding nothing.
For an optional file, use `[ -f x ] && cat x; true` or `if`: a failed `cat` is
not an answer.

**Instead:** if the exit only means "not found", "no match" or "files differ",
the output is complete: use it and do not retry. If stderr shows any other error
(a bad pattern, an unreadable path, a failed `cd`, a missing required file),
that is a real failure: fix it.

The hook stays silent for a probe. Judging it is your job: read the output.
"Not found", "no match" or "files differ" is an answer; anything else is a real
failure.

Next time, end such a probe with `; true` or use `if ...; then ...; fi`; in
PowerShell, end it with `; $global:LASTEXITCODE = 0`.

**The limit:** never add `|| true`, `; true` or `; $global:LASTEXITCODE = 0` to a
typecheck, lint, test, build, audit, a scanner, or any command whose exit code
you will report. A gate passes only on its own clean exit (`quality-gates`).

**For a matcher:** `@probe` only chooses the count a failure goes to. It matches only when every command in the line is such a
look, or `cd`, `echo`, `printf`, `head`, `tail`, `wc`, `cut`, `true` or `pwd`;
nothing is written to a file and there is no heredoc; the last command's exit is
one of the above; and no look or shell signs a complaint (`name: ...`) except a
last `ls` reporting `No such file or directory`, which such an `ls` must show; a
line that opens with `(eval):` or `zsh:` is a complaint too. One
`git`, script, build or `set -e` in the line and it is not a probe. So a
command that contains a check never matches, and `check-red` sits above
`probe-exit` as well.

### runner-unbounded

**Looks like:** `JavaScript heap out of memory`, `ENOMEM` or `Cannot allocate
memory` from a jest or vitest run, or the guard's block telling you to add a
worker cap before the command runs.

**Why:** jest and vitest start about one worker per CPU core by default. On a
28-core machine one uncapped run was measured with 27 workers at about 435 MB
each: roughly 12 GB.

**Instead:** cap the workers on the command line. Every test still runs.

```
npx jest --maxWorkers=N
npx vitest run --maxWorkers=N
npm test -- --maxWorkers=N
pnpm run test --maxWorkers=N
yarn test --maxWorkers=N
```

npm needs the `--` so the flag reaches the script. pnpm and yarn must NOT have
it: they would pass the `--` on, and the runner would read the flag as a file
pattern.

The durable fix is `maxWorkers` in the project's jest or vitest config, so
every run is capped. Do not answer this error by raising `--max-old-space-size`:
that asks for more memory per worker rather than fewer workers. Capping workers
never skips a test.

### check-red

**Looks like:** a typecheck, lint, test, build, audit or scanner exits non-zero.

**Why:** the check found something. In the red step of TDD it is what you set
out to see.

**Instead:** read the output and act on it. It is not a tool error to work around.

### unknown

**Looks like:** anything no row above matches.

**Instead:** read the error text and change the call to address its cause. An
identical call gives an identical failure.
