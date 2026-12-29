---
name: models
description:
  The models concept - any model (statistical, classical ML, imaging, NLP, neural network, reinforcement learning, trial
  analysis, retrieval) whose claimed performance holds on data it never learned from. Routes to sub-skills that narrow
  it per activity (holding out evaluation data first)
invocation: auto
keywords:
  [
    "model evaluation",
    "evaluate a model",
    "machine learning",
    "classifier",
    "regression model",
    "benchmark",
    "holdout",
    "hold-out",
    "data leakage",
    "train test split",
    "test set",
    "validation set",
    "cross-validation",
    "nested cross-validation",
    "benchmark contamination",
    "backtest",
    "look-ahead bias",
    "gold set",
  ]
---

# Models

Handoff: `next: verify`.

**Concept.** A model is worth what it does on data it has never learned from. Every claim about a model (a score, a
ranking, a threshold, a "this beats that") is a claim about such data, so the claim is only as good as the separation
between what the model learned from and what it was judged on. Each node below narrows that space for one activity. The
structure follows [[skill-authoring]] ("Hierarchical skills"); [[writing]] is the reference case.

## Axioms: bind every node

A node may add constraints, never remove these. Source: U for a user preference, L for a limit of the space, E for
evidence (keys in [holdout/references/evidence.md](holdout/references/evidence.md)).

<!-- prettier-ignore-start -->
| # | Axiom | Source | Hard cutoff (never) |
| --- | --- | --- | --- |
| MO1 | **Evaluation data stays out of every decision**: fitting, preprocessing, feature choice, tuning, model choice, and the writing of evaluation items ([[models/holdout]]) | U, E: kapoor2023 | A subagent writing evaluation items while it can see the answers |
| MO2 | **Report the procedure with the number**: data, split, what saw what, and which checks ran | E: kapoor2023 | A score with no split described |
| MO3 | **Compare against a simple baseline** on the same held-out data | E: kapoor2023 | "The deep model reaches 0.9" with no baseline beside it |
| MO4 | **Numbers come from runs**, never estimates or memory; an unmeasured figure says "not measured" ([[verify]]) | U | A latency or accuracy written down before it was measured |
| MO5 | **A surprising result is suspect until explained**: look for the leak or the bug before reporting it | U, E: codeindex2026 | A large gain reported before anyone looked for its cause |
<!-- prettier-ignore-end -->

<!-- prettier-ignore-start -->
| Rule | In | Out | Source |
| --- | --- | --- | --- |
| MO1 | A signature writer that sees only the request | A signature writer that sees the real signature: its top-1 gain read 0.17, against 0.07 from writers who saw only the request | E: codeindex2026 |
| MO2 | "Subject-level split, features selected inside each fold, 3 checks run" | "Accuracy 94%" | E: yagis2021 |
| MO3 | Civil-war models compared with logistic regression on clean splits | Complex models reported as superior with no clean baseline; the gap was leakage | E: kapoor2023 |
| MO4 | "6.1 s for 30 candidates, timed on the installed service" | "About 3 s", estimated under load and written into a decision | E: codeindex2026 |
| MO5 | A trading strategy whose backtest is far above its peers rechecked first | The strongest backtest funded as is: backtests predict live results with R² < 0.025 | E: wiecki2016 |
<!-- prettier-ignore-end -->

## Routing

Use every row that applies: the constraints of all the matching nodes intersect.

| Task                                                                                    | Node                                      |
| --------------------------------------------------------------------------------------- | ----------------------------------------- |
| Splitting data, cross-validation, tuning, benchmarks, gold sets, backtests, leak checks | [[models/holdout]]                        |
| Checking a claim or a result before reporting it                                        | [[verify]] (outside this concept; linked) |
| Writing up an evaluation for people                                                     | [[writing/report]] (outside this concept) |
| Python implementation of the model or the evaluation                                    | [[code]] (outside this concept; linked)   |

Not yet written, to research in chunks as needed: metrics and uncertainty (confidence intervals, noise floors),
baselines and ablations, data quality and label errors, distribution shift and external validation, reproducibility
(seeds, pinned data and model versions), hyperparameter search, and causal claims. Until a node exists, the axioms above
decide.

## Regularization

1. A node narrows the space and never widens it. A node that seems to need an exception to an axiom means the axiom
   changes here, with the user.
2. Matching nodes intersect.
3. A conflict between siblings goes to the node more specific to the task, recorded as an example in both nodes.
4. Examples carry their source (U, L, E), and hard cutoffs are marked "never".
5. A rule that binds every node is an axiom (MO). A rule for one node goes in that node's table with its prefix (HO for
   `holdout`).

## Map

```mermaid
flowchart LR
    M[models] --> HO[holdout]
    HO --> EV[holdout/references/evidence]
    M -.-> V[verify]
    M -.-> RP[writing/report]
    M -.-> C[code]
```

Every node links back to `models` (not drawn), so losing any one node strands no other ([[skill-authoring]] A29). Check:
`llm-skills-network build --graph --connectivity models`.
