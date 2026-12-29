---
name: verify
description: Run verification commands before claiming completion. Evidence before claims.
invocation: auto
allowed-tools:
  - Read
  - Bash
---

# Verification Before Completion

Handoff: `next: done`.

**Evidence before claims, always.**

## The Gate

1. Identify verification command
2. Execute full command fresh
3. Read complete output + check exit code
4. Verify output confirms claim
5. Only then make claim

Skip any step = lying, not verifying.

## Requirements by Task

| Task                | Must Have                                                                             | Insufficient         |
| ------------------- | ------------------------------------------------------------------------------------- | -------------------- |
| Tests pass          | Actual output showing 0 failures                                                      | "should pass"        |
| Build succeeds      | Build command with exit 0                                                             | Linter passing       |
| Bug fixed           | Original symptom test passes                                                          | Code changes assumed |
| Regression          | Red-green cycle verified                                                              | Single passing run   |
| Style/naming clean  | `python3 ~/.config/harnesses/scripts/style_gates.py <paths>` run fresh, output pasted | "ruff passed" alone  |
| Model or eval score | The split, what saw what, and the leak checks run ([[models/holdout]] HO12)           | The score alone      |

## Red Flags — Stop

- "should", "probably", "seems to"
- Satisfaction before verification
- Trusting success reports without independent check
- Any wording implying success without running verification

## Why

Broken trust, shipped undefined functions, wasted time on false completions. Run the command. Read the output. Then
speak.
