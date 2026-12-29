---
name: models/holdout
description:
  Holding out evaluation data so a model's score measures data it never learned from - splits, leakage checks, tuning
  without peeking, and blind evaluation items
invocation: auto
keywords:
  [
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

# Holding out evaluation data

Handoff: `next: done`. Node of [[models]]: its axioms (MO1–MO5) bind every rule here.

**Concept.** A model's score means something only for data that nothing in the modeling process has seen: not the fit,
not the preprocessing, not the feature choice, not the tuning, not the person or agent who wrote the test items. Any
path from the test data back into those steps is a leak, and a leak turns memory into apparent skill. Leakage usually
inflates a number; it becomes catastrophic when decisions about people or money rest on that number. Cases, figures and
sources: [references/evidence.md](references/evidence.md).

## Rules

<!-- prettier-ignore-start -->
| # | Rule | Check |
| --- | --- | --- |
| HO1 | **Split first.** Everything that learns from data (scaling, imputation, feature or gene selection, vocabulary, dimensionality reduction) is fit inside the training fold only | The pipeline's first data step is the split; no fit sees a test row |
| HO2 | **Split by the unit of independence**: patient, subject, molecule, document, user, location, time period. No unit appears on both sides | Group ids in train and test have an empty intersection |
| HO3 | **Remove duplicates and near-duplicates across splits** before evaluating, and report how many were found | A similarity search between test and train ran; the count is reported |
| HO4 | **Respect time.** Train on the past, test on the future; a feature must exist at prediction time, and the population must include what later disappeared | No feature or record is dated after the prediction moment; dropped units are included |
| HO5 | **Tune on validation, test once.** Choosing settings, models or thresholds by a score makes that score optimistic; report a different set, or use nested cross-validation | The reported score comes from data no choice was made on |
| HO6 | **Count every look at a holdout.** Each comparison against it leaks a little; budget the looks, or refresh the holdout | The number of evaluations against the holdout is recorded |
| HO7 | **Whoever writes or labels an evaluation item never sees the answer.** That includes subagents: each stage gets only what a real user would have at that moment | Briefs and inputs of item writers contain no answer fields |
| HO8 | **Fix the analysis before seeing results**: outcome, metric, split and comparisons are written down first | A dated plan exists from before the first evaluation |
| HO9 | **Check a pretrained model for contamination** before trusting a public benchmark score | Overlap between the benchmark and the training data was measured, or the benchmark postdates the training data |
| HO10 | **Hold out environments, not only episodes**: test an agent on seeds, levels or settings it never trained on | Test environments are disjoint from training ones |
| HO11 | **An internal holdout doesn't show deployment performance.** Claim performance elsewhere only from external data | A claim about another site, period or population cites an external test |
| HO12 | **Run a leak check and allow no leak.** Nothing is scored until the check finds zero: remove or replace every flagged item, never set a tolerated rate. A surprising gain is a leak until shown otherwise | The check has no threshold or override; the report lists the checks run (HO1–HO10) and their results |
<!-- prettier-ignore-end -->

## Examples

Source: E (evidence, with its key in [references/evidence.md](references/evidence.md)), U (user preference), L (a limit
of the space). An out example marked "never" is a hard cutoff.

<!-- prettier-ignore-start -->
| Rule | In | Out | Source |
| --- | --- | --- | --- |
| HO1 | Genes chosen within each training fold: colon-cancer error about 15% | Genes chosen on all samples, then cross-validated: 6.5% (never) | E: ambroise2002 |
| HO1 | Connectome features selected inside the fold: attention problems predicted at chance (r = 0.01) | Features selected on all subjects: r = 0.48 | E: rosenblatt2024 |
| HO2 | Brain MRI split by subject: about 50–71% accuracy | Split by slice, so each subject's other slices sit in training: over 92–94% | E: yagis2021 |
| HO2 | Spatial blocks for nearby forest plots | Random split of neighboring plots: AUROC overestimated by 0.167–0.213 | E: schratz2019 |
| HO3 | Test complexes with a near-duplicate in training removed (a cleaned split) | 49% of benchmark complexes have near-duplicates in training | E: horn2025 |
| HO3 | Duplicate test images purged from CIFAR before ranking models | 3.3% (CIFAR-10) and 10% (CIFAR-100) of test images duplicated in training | E: barz2020 |
| HO4 | Fund returns computed over every fund that existed, dead ones included | Only funds alive today: returns overstated by 0.07% to 1% a year | E: carhart2002 |
| HO4 | A patient ID tells you nothing about the label, checked by modeling the label from it alone | Patient IDs that predicted cancer, from merged institutions | E: rosset2010 |
| HO5 | Tuning in an inner loop, error reported from the outer loop: chance on noise, as it should be | Tuned CV error reported directly: under 30% error on 18.5% of pure-noise datasets | E: varma2006 |
| HO5 | Reuse-gate threshold chosen on 150 cases, reported on the other 150 | Threshold chosen and reported on the same cases | E: codeindex2026 |
| HO6 | Each comparison against the holdout logged, and the holdout replaced when the budget runs out | 888 strategies refined against their backtests: backtest Sharpe predicts live results with R² < 0.025 | E: wiecki2016 |
| HO6 | A factor counted with every other factor tried, at t > 3.0 | 452 published anomalies, 65% failing at t = 1.96 on replication | E: harvey2016, hou2020 |
| HO7 | Search requests taken word for word from issues opened before the function they led to was written | A subagent wrote each request while reading the function: 32% of a request's words were in that function's docstring, against 4% for a random one's (never) | E: codeindex2026, U |
| HO7 | A writer who gets only what a user would have at that moment | A subagent wrote draft signatures while looking at the real ones: top-1 0.48 → 0.65 (never) | E: codeindex2026, U |
| HO7 | Outcome assessors blinded to treatment | Unblinded assessment of subjective outcomes: effects exaggerated (ratio of odds ratios 0.75) | E: wood2008 |
| HO8 | Primary outcome registered before the trial starts | Outcome chosen after seeing data: 57% of large trials positive before registration, 8% after | E: kaplan2015 |
| HO9 | Benchmark items checked against the open training corpus; scores reported on the clean subset | A code model scored on a benchmark whose solutions sit in its training data | E: riddell2024 |
| HO10 | Agents trained on some procedurally generated levels and tested on new ones | Trained and tested on the same levels: no measure of generalization | E: cobbe2019, zhang2018 |
| HO11 | A sepsis model's claim limited to the hospitals it was tested in until an outside test exists | Deployment elsewhere on the strength of internal numbers: AUC 0.63 at an outside hospital | E: wong2021 |
| HO12 | Model info sheet listing the split, every fit step and the checks | Civil-war prediction papers whose complex models beat logistic regression only through leakage | E: kapoor2023 |
| HO12 | One flagged answer fails the set; the 11 flagged pairs left out, and every search configuration in use measured again | A 10% leak limit that let 11 of 300 flagged answers through (never) | U, E: codeindex2026 |
| HO12 | Signature gain double the expected size: leak hunted before reporting | The gain written into the README and the skill first (never) | E: codeindex2026, U |
<!-- prettier-ignore-end -->

Not every failure is a leak. A clean internal split can't catch an error in the data itself (mislabeled or duplicated
samples, baggerly2009), a shortcut that holds in every split of one source (degrave2021), or a shift between the test
data and the world (recht2019, homebuying2021). HO11 and [[verify]] cover those: external data, and checking the data
before the model.
