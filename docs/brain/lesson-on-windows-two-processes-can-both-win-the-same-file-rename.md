---
id: lesson-on-windows-two-processes-can-both-win-the-same-file-rename
title: "On Windows two processes can both win the same file rename"
type: lesson
domain: concurrency
confidence: observed
verified_by: "cargo test --locked --test agy_queue"
created: 2026-12-23
updated: 2026-12-23
outcome: failure
signals:
  - "drains_at_once_deliver_each_note_exactly_once left: 2 right: 1"
tags:
  - agent-team
  - lesson
  - concurrency
---

# On Windows two processes can both win the same file rename

> [!abstract] Essence
> Do not claim a queue item by renaming it. Create a claim file with create_new, read the item, delete the item, then delete the claim.

## Mechanism & Invariant

Do not claim a queue item by renaming it. Create a claim file with create_new, read the item, delete the item, then delete the claim.

## What Was Tried

- fs::rename to a per-process name: exclusive on Linux and macOS, but on Windows both callers can succeed and the item is delivered twice

## Reuse When

Several processes take work from one folder and the code must run on Windows

## Verification & Evidence

- **Confidence**: `[observed]`
- **Verified by**: `cargo test --locked --test agy_queue`

## Graph Links

- [[00-MOC]]
