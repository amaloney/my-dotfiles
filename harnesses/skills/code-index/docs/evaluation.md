---
audience:
  role: the dotfiles owner, or an agent working for them, about to change the search, a model or a threshold
  situation: a change that should make search better, and a need to show that it does
  knows: the search stages (README.md in the code-index repo, "Search ranking"), Python, basic statistics
  needs: rules that keep a measurement honest, the procedure for the gold set, and the current numbers
  task: measure a change and decide whether to keep it
  conditions: unhurried; a full evaluation run takes 10 minutes to an hour on CPU
  limits: unknown
  register: technical reference
  vocabulary: gold set, tuning half, leak, top-k, recall, false alarm; defined at first use
---

# Measuring the code index without fooling ourselves

A measurement is worth something only if nothing that produced the score could see the answer. On 2026-12-19 that
failed: a subagent wrote evaluation queries while looking at the functions they were scored against. The leaked queries
made the draft signature look like it raised top-1 accuracy from 0.48 to 0.65. The repair on 2026-12-20 rewrote the
draft signatures blind but kept the requests, whose writers had also read the functions, so that set leaked too. Both
sets and every number from them are withdrawn.

## Rules

The rules for any model evaluation belong to the `models` skill: its axioms (MO) and its `holdout` node (HO), with cases
from medicine, drug discovery, finance, vision, language models and reinforcement learning
(`skills/models/holdout/references/evidence.md`). How each applies to the code index, and what happened here:

<!-- prettier-ignore-start -->
| Rule | Applied to the code index | What happened |
| --- | --- | --- |
| HO7 | No one who writes any part of a gold item has seen the answer, and no model writes one: requests are issue titles from before the function existed | Subagents wrote draft signatures while seeing the real ones (74 of 250 shared a distinctive name), and wrote requests while reading the function: 32% of a request's words were in its docstring, against 4% for a random function's |
| HO12 | The leak check allows no leak, and it can't prove a set clean: it compares names. HO7 is what keeps leaks out | The check first looked for the function's own name only, then allowed a 10% rate. With both fixed, it still passed a set whose requests paraphrased docstrings |
| HO3 | Nothing in the indexed corpus is derived from the answers | The builder ignored `exclude_patterns`, so tests were embedded. Dropping them raised top-1 on commit-subject queries from 0.335 to 0.40, and the gate statistic's separation (AUROC) from 0.62 to 0.70. The early gate calibration used test-name queries, whose near-identical test hits counted as wrong |
| HO5 | Choose settings on the tuning half; report the other half | Issues are split in two with a fixed seed: one half chooses thresholds, the other is reported. Issues that share an answer stay in the same half |
| MO5 | A gain that surprises is a leak until shown otherwise | The signature's jump from 0.48 to 0.65 top-1 was taken at face value and written into the README and the skill before anyone looked for the leak |
| MO4 | Time the installed service on an idle machine; an estimate is not a measurement | Under load, the reranker was estimated at about 3 s for 30 candidates. Timed on the installed service it takes 6.1 s |
| CI1 | Change one search stage at a time; a stage that moves no number is a suspected bug | The lexical search first fed only the candidate pool. It changed which results were considered but never their order, so it moved no number; fusing it into the final order made it count |
| CI2 | Public benchmarks shortlist models; this repo decides | The embedding model's card reports a code-retrieval (CoIR) score of 79.3; the public benchmark result files for the same model average 71.1 |
| CI3 | A threshold belongs to one model: change a model, re-measure every threshold on it | The gate threshold of 0.8 was set for the previous model. With the current one it misses 93% of the answers |
| CI4 | Leave the environment alone while a run is going | `make sync` rebuilt the environment during a reranker run; the run crashed when a certificate file vanished |
<!-- prettier-ignore-end -->

## The gold set

Each request is the title of a conda issue, word for word. Its answers are the functions that the change closing the
issue added. The issue was opened before that work began, so its author can't have seen them. No model writes or edits
any part.

1. **Collect** the issues, the pull requests that closed them, and every issue's rename history.
2. **Mine** the pairs: `code-index eval mine`. It uses the title as it stood when work began, and leaves out an issue
   opened later, one whose rename history is missing, one with more than five answers, and one that names an answer.
3. **Check for leaks** (HO12): `code-index eval check`. One leak fails the set, and no option relaxes that.
4. **Choose** a configuration on the tuning half: `code-index eval run`. Its gate rates look better than they are, since
   the gate threshold is fitted on that same half. Issues that share an answer stay in the same half (HO2).
5. **Report** the final choice once: `code-index eval run --half report`. The threshold still comes from the tuning half
   (HO5).

To count functions a fix edited, not only those it added, index the repo as it stood at an earlier commit and mine with
`--cutoff <that commit>`. Only fixes begun in the year after it count, so the index can't hold them. `eval run` then
refuses an index built at another commit, or one holding a thread that is newer than the cutoff or about a test issue.

Each configuration's `ranks` list holds every question's result, so two runs can be compared question by question.

The other `code-index eval` tasks don't use this set. `gate` calibrates the gate thresholds on mined ground truth,
`time` times the reranker per pool size, and `embeddings` and `procedures` compare models and search procedures. `gate`,
`embeddings` and `procedures` need the `code-index[eval]` extra. Run them from the indexed repo, or pass `--repo`;
`code-index eval <task> --help` lists each one's options.

Known limits:

- An issue often describes a symptom, not the function that fixes it, so the task is harder than an agent's usual
  request.
- The set holds no draft signatures: a model writing them may have seen conda's source in training. What the draft
  signature adds is therefore not measured.
- The embedding and reranker models may have seen conda's public code and issues in training (HO9). That has not been
  measured.
- One repo (conda) only, and a small set, so only large differences mean anything.

## Metrics

| Metric         | Meaning                                                                                                       |
| -------------- | ------------------------------------------------------------------------------------------------------------- |
| Top k          | Share of requests whose answer is among the first k results                                                   |
| Module top 3   | Share whose answer's module is among the three modules the gate suggests                                      |
| Recall         | Share of answerable requests for which the gate says `similar`                                                |
| False alarm    | Share for which the gate still says `similar` after the answer is removed, simulating code that doesn't exist |
| Gate threshold | The cut that best separates recall from false alarm on the tuning half                                        |

## Current numbers (issue gold set, 2026-12-21)

67 issues, no leak found; 33 chose the thresholds and 34 are reported. The rules were fixed before the only scoring run.

| Search                       | Top 1 | Top 5 | Top 10 | Module top 3 | Gate threshold | Recall | False alarm | Median time |
| ---------------------------- | ----- | ----- | ------ | ------------ | -------------- | ------ | ----------- | ----------- |
| meaning only, no propagation | 0.21  | 0.35  | 0.38   | 0.41         | 0.78           | 0.09   | 0.15        | 0.8 s       |
| meaning, propagated          | 0.21  | 0.35  | 0.38   | 0.41         | 0.78           | 0.09   | 0.15        | 0.8 s       |
| no propagation, + lexical    | 0.21  | 0.38  | 0.53   | 0.53         | 0.78           | 0.09   | 0.12        | 0.8 s       |
| propagated, + lexical        | 0.26  | 0.44  | 0.53   | 0.53         | 0.78           | 0.09   | 0.12        | 0.9 s       |
| + reranker over the top 10   | 0.26  | 0.47  | 0.53   | 0.53         | 0.98 (rerank)  | 0.00   | 0.00        | 4.2 s       |

What these numbers can and can't say:

- **They are rough.** One issue moves a score by 0.03. The 95% interval (Wilson) for the last row's top 1 is 0.15 to
  0.43, and for its top 5, 0.31 to 0.63.
- **No stage is shown to help.** Lexical search has the largest rise, 0.38 to 0.53 at top 10. That is 5 issues out of
  34, too few to settle it. The reranker found one more issue at top 5 and none at top 1.
- **The gate's verdict shows no skill here.** False alarms are as common as correct passes, and the reranker's threshold
  passes nothing. The thresholds in use, 0.75 and 0.89, were not scored on this set, so they stay, still provisional.
- **The drop from the withdrawn numbers isn't the size of the leak.** Issue titles describe symptoms, not functions, and
  carry no draft signature, so the task is harder too.

The reported half has now been looked at once. Choosing a setting from this table and quoting it again would leak (HO6);
a new choice needs new issues. Report: `.harness/research/2026-12-21/gold-issues/report.json` in the dotfiles repo.

## Withdrawn numbers (request writers saw the functions, 2026-12-21)

Kept only to show what was withdrawn; don't quote them. The leak check flagged 11 of the 300 pairs, so `merge` left them
out: 289 remain, 144 for tuning and 145 reported.

| Search                       | Top 1 | Top 5 | Top 10 | Module top 3 | Gate threshold | Recall | False alarm |
| ---------------------------- | ----- | ----- | ------ | ------------ | -------------- | ------ | ----------- |
| meaning only, no propagation | 0.40  | 0.70  | 0.81   | 0.72         | 0.72           | 0.33   | 0.25        |
| meaning, propagated          | 0.43  | 0.70  | 0.81   | 0.72         | 0.72           | 0.34   | 0.25        |
| + lexical                    | 0.50  | 0.73  | 0.79   | 0.70         | 0.73           | 0.29   | 0.16        |
| + draft signature            | 0.58  | 0.83  | 0.87   | 0.73         | 0.76           | 0.33   | 0.12        |
| + reranker over the top 10   | 0.64  | 0.86  | 0.87   | 0.73         | 0.87 (rerank)  | 0.51   | 0.24        |

The small rises over the 2026-12-20 table are not a gain: dropping pairs also reshuffled the two halves. Over both
halves together, top-1 went from 0.55 to 0.53 with the draft signature and from 0.62 to 0.61 with the reranker. The
settings stay at 0.75 (similarity) and 0.89 (rerank): both new cuts are within 0.02 of them, and the recall and false
alarms above were measured at the new cuts. These runs shared the machine with other work, so they give no timings.
Reports: `.harness/research/2026-12-21/gold-eval-clean*.json` in the dotfiles repo.

## Withdrawn numbers (the same requests, with the 11 flagged pairs, 2026-12-20)

| Search                       | Top 1 | Top 5 | Top 10 | Module top 3 | Gate threshold | Recall | False alarm | Median time |
| ---------------------------- | ----- | ----- | ------ | ------------ | -------------- | ------ | ----------- | ----------- |
| meaning only, no propagation | 0.41  | 0.69  | 0.79   | 0.66         | 0.73           | 0.29   | 0.18        | 0.8 s       |
| meaning, propagated          | 0.41  | 0.65  | 0.81   | 0.66         | 0.73           | 0.29   | 0.18        | 0.8 s       |
| + lexical                    | 0.49  | 0.71  | 0.74   | 0.65         | 0.72           | 0.31   | 0.19        | 0.8 s       |
| + draft signature            | 0.56  | 0.80  | 0.84   | 0.69         | 0.75           | 0.39   | 0.21        | 0.9 s       |
| + reranker over the top 10   | 0.61  | 0.84  | 0.84   | 0.69         | 0.89 (rerank)  | 0.47   | 0.18        | 5.0 s       |

The reranker over the top 30 scored 0.61 / 0.86 / 0.89 (top 1 / 5 / 10), with the same gate threshold, recall 0.47 and
false alarm 0.19, at a median 16 s; the default stays at 10. In the propagation weight grid (package and module weights
of 0, 0.1 and 0.25, with lexical and signature), top-1 ranged from 0.53 to 0.56 and the best weights on the tuning half
(package 0.1, module 0) scored 0.54 on the reported half. All within noise, so the default stays at 0.1 / 0.1. Reports:
`.harness/research/2026-12-20/gold-eval-*.json` in the dotfiles repo.

## Numbers corrected on 2026-12-20, since withdrawn too

| Claim                                 | Leaked gold set (withdrawn) | Blind gold set                 |
| ------------------------------------- | --------------------------- | ------------------------------ |
| Top-1 with the draft signature        | 0.65                        | 0.56                           |
| Top-5 with the draft signature        | 0.85                        | 0.80                           |
| Propagation weights                   | "chosen" at 0.1 / 0.1       | within noise; kept, not chosen |
| Reranker gate threshold               | 0.5 (placeholder)           | 0.89                           |
| Reranker pool                         | 30 (untimed)                | 10                             |
| Similarity gate threshold             | 0.76                        | 0.75                           |
| Gate recall / false alarm at that cut | 0.38 / 0.20                 | 0.39 / 0.21                    |
