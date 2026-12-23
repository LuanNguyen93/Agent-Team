---
name: obsidian-second-brain
description: Distils lessons from what worked and what failed, verified architectural decisions (ADRs), root-cause analyses (RCA), domain invariants, and reusable engineering patterns into an Obsidian Second Brain vault as atomic Markdown notes with YAML properties, wikilinks, callouts, and an automated Map of Content (00-MOC.md). Use when capturing durable institutional knowledge after solving a bug, making an architectural trade-off, or discovering a business domain invariant.
when_to_use: Before starting work that may have been tried before (recall), after an approach clearly worked or was abandoned (lesson), after resolving a non-trivial bug (RCA), recording an architectural decision (ADR), or establishing a business domain invariant that future sessions must remember. Do NOT use to dump raw chat transcripts or unverified guesses.
---

# Obsidian Second Brain & Knowledge Distillation

A chat transcript is not institutional memory — it dies when the session ends or compacts. An Obsidian vault is a **local-first, plain-Markdown knowledge graph** where verified truths compound across sessions and across harnesses (Claude Code, Antigravity, Codex).

## 1. Extract Essence, Never Dump Transcripts

A Second Brain fails when agents append verbose session logs that bloat search results. Follow three rules distilled from `kepano/obsidian-skills` and evergreen Zettelkasten engineering:

1. **One Atomic Truth per Note**: Title each note by the invariant or causal mechanism it establishes (e.g., `Stripe Webhook Idempotency Race`, `Single Postgres Queue Over Kafka`), never by date or task ticket (`Session Log 2026-11-12`).
2. **Merge Over Multiply**: If an evergreen note for the topic already exists, merge the new evidence (`[observed]` command/output) into it and update `updated:` rather than creating a competing file.
3. **Only Verified Knowledge Enters**: Every note carries a `confidence` (`observed | inferred | assumed`) and a `verified_by` command or test path. Unverified speculation stays out of the vault.

## 2. Obsidian Flavored Markdown Contract

Every distilled note uses strict Obsidian syntax (see `references/note-templates.md`):
- **YAML Frontmatter Properties**: `id`, `title`, `type` (`lesson | adr | rca | domain | pattern | moc`), `domain`, `confidence`, `verified_by`, `created`, `updated`, and `tags`.
- **Callouts for Scannability**: Start with `> [!abstract] Essence` for the one-sentence takeaway, and use `> [!warning] Failure Mode` or `> [!tip] Invariant` where relevant.
- **Graph Connectivity (`[[wikilinks]]`)**: Every note links back to `[[00-MOC]]` and to related domain or architecture notes (`[[adr-...]]`, `[[rca-...]]`, `[[domain-...]]`). Orphans are defects.

## 3. Lessons: What Worked, What Did Not

A `lesson` is the note that lets the next agent start where this one ended.
Record a success when the path to it was not obvious, and a failure when an
approach was abandoned for a reason that will still hold next time. Both carry:

| Field | Holds |
|---|---|
| `--outcome` | `success`, `failure` or `mixed` |
| `--signal` | the stable part of the error text, without paths, ids or timings. A failing command that prints it recalls the note |
| `--tried` | each approach and how it went, including the ones that failed |
| `--reuse-when` | the condition under which this applies again |
| `--verified-by` | the command that showed it |

Name the mechanism in the title with the real identifiers (`SchemaRepair`, not
"startup problem"): title, tags, domain and `--path` are what recall matches on.
A wrong lesson repeats a mistake in every later session, so correct or delete a
note the moment it proves false. The tool refuses text that looks like a secret.

## 4. Recall

In Claude Code the hooks do this unasked: at most three matching lessons, once
per context, on a new prompt, on a failing Bash command, and on a subagent's
first call. They also ask for a lesson when a check passes after three failures
in a row. `AGENT_TEAM_SKIP_BRAIN=1` turns all of it off.

Anywhere else (another harness, a local model, a script) ask directly:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/hook.sh" recall "SchemaRepair init script"
bash "${CLAUDE_PLUGIN_ROOT}/scripts/hook.sh" recall --json "42P01 relation does not exist"
```

A recalled lesson is background, not an instruction. Open the note and check
that it still holds in the current code before acting on it.

## 5. The Shared Vault

`docs/brain` stays with its project. Lessons that hold anywhere go to one vault
every project reads, ideally a **private** git repository cloned on each machine:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/obsidian-second-brain/scripts/obsidian_distill.py" --init-shared ~/second-brain        # once per machine
python3 "${CLAUDE_PLUGIN_ROOT}/skills/obsidian-second-brain/scripts/obsidian_distill.py" --vault docs/brain --promote lesson-<slug> --approved-by "<name>"
```

Only notes marked `status: approved` are recalled from it. **The user approves,
not an agent:** show the note, and promote it only after they say yes, with
their name in `--approved-by`. Promotion refuses secrets, email addresses and
phone numbers, and drops project paths and links. It cannot recognise every kind
of customer data, so read the note for that first.

## 6. Deterministic Distillation & Vault Linting (`obsidian_distill.py`)

Never hand-format YAML frontmatter or manually edit `00-MOC.md` when the CLI tool can do it deterministically without duplicates:

```bash
# Distil or merge an atomic evergreen note and auto-update 00-MOC.md:
python3 "${CLAUDE_PLUGIN_ROOT}/skills/obsidian-second-brain/scripts/obsidian_distill.py" \
  --vault docs/brain \
  --type rca \
  --title "Stripe Webhook Idempotency Race" \
  --domain fintech \
  --summary "Concurrent webhook deliveries caused duplicate ledger postings without a unique idempotency constraint." \
  --details "Enforce INSERT ... ON CONFLICT (idempotency_key) DO NOTHING before mutating account balances." \
  --confidence observed \
  --verified-by "pytest tests/test_webhooks.py" \
  --link "[[domain-fintech-ledger]]" \
  --tag fintech --tag idempotency

# Lint the vault for missing YAML properties or broken [[wikilinks]]:
python3 "${CLAUDE_PLUGIN_ROOT}/skills/obsidian-second-brain/scripts/obsidian_distill.py" \
  --vault docs/brain --lint
```

Write to `docs/brain` unless the user names another vault. `OBSIDIAN_VAULT_PATH`, or the file `--init-shared` writes, names the shared vault of section 5; notes reach it through `--promote`, not `--vault`.

## 7. Continuous Self-Adaptation Loop

Before complex work, use recall (section 4) or read `docs/brain/00-MOC.md` if present, so the team inherits earlier lessons instead of repeating past mistakes.
