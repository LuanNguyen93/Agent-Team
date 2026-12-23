# ADR-0010: Second-brain recall lives in the hook kernel

- **Status**: accepted
- **Date**: 2026-12-23
- **Deciders**: user (asked for the second brain to teach future agents)
- **Builds on**: ADR-0009

## Context

The vault was write-only. In one project's WSL logs no main session opened
`docs/brain` and it held a single note. That note, recorded on 2026-12-14, said
every init script must be listed in `SchemaRepair`. On 2026-12-18 unlisted
scripts broke the test environment.

## Decision

- **Hooks recall; agents are not asked to remember to.** The kernel searches on
  `UserPromptSubmit`, `PostToolUseFailure` for Bash, and a subagent's first
  `PreToolUse`: at most three notes, one line each, once per context.
- **Matching is lexical.** A note matches when the text contains one of its
  `signals`, or when enough words of its title, tags, domain and paths appear
  within 40 words of each other. No embeddings: that would need a model or a
  service inside a hook, for vaults of tens to hundreds of notes.
- **A lesson is asked for when a check passes after three failures in a row.**
  One red run is ordinary TDD. Behind a pipe the exit code is unknown, so the
  output decides.
- **Notes stay plain Markdown**, and `hook.sh recall --json` serves agents that
  have no hooks.
- **The shared vault recalls only notes a person approved.** It reaches every
  project, so a wrong or poisoned note there costs the most.

## Evidence

Replayed over the logs of one project (224 prompts, 114 subagent tasks, about
3,600 Bash calls) against a vault of four notes, one of them from that project.
Counting words anywhere in the text recalled the note in 38 tasks. Requiring
them close together gave 22, and all 22 dealt with init scripts or
`SchemaRepair`. Six tasks that mention `SchemaRepair` in passing got nothing.
The three unrelated notes were never recalled. A lesson was asked for 14 times,
each after a real check had failed three to seven times.

## Trade-offs

- One relevant note is a small sample. Precision on a large vault is unmeasured.
- Lexical matching misses a paraphrase, and a prompt in another language matches
  only through identifiers.
- Approval is a name passed to `--promote`. The tool cannot tell a person from an
  agent, so it rests on agents following the skill, and on the user reviewing
  the shared repository's history.
- The secret and personal-data patterns catch common shapes, not every one.
- `OBSIDIAN_VAULT_PATH` now names the shared vault, so unapproved notes in an
  existing personal vault are not recalled from it.
- An abandoned approach has no mechanical signal. Recording one relies on the
  `debugger` agent and the skill.
- Every machine needs its own clone of the shared vault. Hooks never use the
  network, so pulling it is up to the user.
