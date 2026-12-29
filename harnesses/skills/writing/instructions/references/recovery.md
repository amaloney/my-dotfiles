# Recovery templates

Templates for section C of [../SKILL.md](../SKILL.md). The rules (I13–I20) live there; this file holds the shapes they
take.

## Error table: under every step that can fail (I16, I17)

```markdown
| What you see                  | Why                                         | Fix                                                       |
| ----------------------------- | ------------------------------------------- | --------------------------------------------------------- |
| App keeps saying "Searching…" | The phone and speaker can't hear each other | Stand within 3 m of the speaker; check Bluetooth is on    |
| "Setup failed (error 1102)"   | The speaker didn't get the network password | Go back to step 4 and choose the network again            |
| Light flashes orange          | The speaker lost power during setup         | Unplug it for 10 s, plug in, start again at step 1 (safe) |
```

- **What you see**: the literal message or symptom, quoted as the screen shows it, or described by presence and position
  (I1).
- **Why**: one plain sentence, with no blame (I18).
- **Fix**: the cheapest fix first. A destructive fix goes last and says what it erases (I17). If the fix doesn't work,
  point to the next row or to a named section.

A short list works as well as a table for one or two rows:

```markdown
**Went past the right time?** Keep holding the middle bar and fast. The numbers go all the way round and come back.
Nothing will break.
```

## Branch and return (I15)

```markdown
**Not right?** Go back to step 3 on page 4. Hold the middle bar and fast until the dot comes or goes. Then do step 4
again, and come back here.
```

Three parts, always: **where to go** (step plus page or section), **what to redo**, **where to come back**.

## Paired change (I11)

```markdown
**A.** Slide the middle switch to **OFF**. This keeps the alarm quiet while you set the time. Step E turns it back on.
Don't skip step E.
```

## Normal states (I4)

```markdown
| You see                    | It means                        |
| -------------------------- | ------------------------------- |
| No dot                     | Morning, alarm off              |
| A dot on the left          | Afternoon or evening, alarm off |
| Dots on the left and right | Afternoon or evening, alarm on  |
| A dot on the right         | Morning, alarm on               |
```

## Symptom index (I19, I20)

The last section of the reader's document. Each heading is a question phrased in the words of what the reader sees, and
the answer is the fix, or a pointer to a named section and page.

```markdown
### IF SOMETHING LOOKS ODD

**Small numbers counting up 1, 2, 3, once a second?** The middle switch is resting in the middle. Slide it all the way
to the left, to ON.

**The alarm rang at the wrong time?** Set the alarm again (TO SET THE ALARM, page 3). At step 5, check the dot on the
left.

**Still not right?** That's all right. Phone for help: the number is on the first page.
```

The contact on the last line is a blank the helper fills in. The helper doc's checklist includes filling it in.

## Helper checklist (I24, [[writing/reader-test]] R9)

In the helper doc, not the reader's:

1. Fill in every blank in the reader's copy (times, contacts).
2. Run the task once with the reader's copy, a short test included (a test alarm 2 minutes ahead, a test print).
3. Add physical aids where a control has no label (a sticker, not in a color the reader can't see).
4. Watch the reader do it once while you stay quiet. Every stall is a step to rewrite.
5. Mark each device fact as documented (with a source) or inferred (with the evidence).
