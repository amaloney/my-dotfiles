# Evidence: what happened when evaluation data was not held out

This catalog backs [[models/holdout]]. It defines no rules. Each case gives the mechanism, the severity, and a figure
quoted from the source; "not reported" means no captured source gave one. Research notes and captures, from 2026-12-20,
are in the dotfiles repo's `.harness/research/2026-12-20/data-leakage/` (not tracked).

**Finding.** Leakage almost always inflates a number rather than causing a disaster by itself. It becomes catastrophic
when a decision about people or money rests on the inflated number. Among the cases found, the ones with direct harm
(patients enrolled on a false predictor, a home-buying model that lost money) were caused by errors or distribution
shift, not by a documented leak. A held-out test would have caught some of them; an external one, most. No source found
ties a dollar loss directly to a leaked backtest.

## Why no leak is small enough to allow

- **Its size can't be guessed.** Repeating 20% of subjects raised r by 0.04 for age and 0.28 for attention problems in
  the same dataset; weaker models gained more (rosenblatt2024).
- **Its direction can't be guessed.** Leaky covariate regression consistently lowered scores, so no fixed correction
  works (rosenblatt2024).
- **Small samples make it worse.** One leak type moved r by −0.34 to 0.25 at 100 subjects, and by −0.12 to 0.13 at 400
  (rosenblatt2024).
- **It can pick the wrong model**, one "outperformed in deployment by a leakage-free model that could have otherwise
  been built" (kaufman2011).

Some leaks do little: family leakage moved r by 0.00 to 0.02 (rosenblatt2024), and contamination barely reordered 47
public language models, though it inflated their scores (xiao2026). Only a clean re-run shows which kind a leak is, and
then the clean number is the one to report.

## Severity scale

| Severity     | Meaning                                                            |
| ------------ | ------------------------------------------------------------------ |
| catastrophic | people harmed or treated on a false result, or a large money loss  |
| costly       | money, trials or research years spent on a result that didn't hold |
| inflated     | a published or reported number is wrong; conclusions may be        |
| benign       | a small inflation that changes no decision                         |

## Leakage cases

<!-- prettier-ignore-start -->
| Key | Field | Mechanism | Severity | Figure (quoted from the source) |
| --- | --- | --- | --- | --- |
| kapoor2023 | 17 sciences | eight leakage types; civil-war prediction | inflated | errors in "17 fields ... collectively affecting 329 papers"; complex models "fail to reproduce due to data leakage" |
| ambroise2002 | cancer genomics | gene selection on all samples, before cross-validation | inflated | colon: leave-one-out error 6.5% with selection bias; about 15% with it removed |
| dupuy2007 | cancer genomics | incorrect cross-validation, among other flaws | inflated | 21 of 42 studies (50%) had at least one major flaw |
| varma2006 | method (null data) | tuning by cross-validation, reporting the same score | inflated | on pure noise, tuned CV error under 30% on 18.5% of datasets (shrunken centroids) and 38% (SVM); true error was chance |
| yagis2021 | brain MRI | slices of one subject in both train and test | inflated | over 92–94% accuracy with a slice split; about 50–71% with a subject split |
| bussola2019 | digital pathology | tiles of one subject in both train and test | inflated | scores "inflated up to 41%" |
| rosenblatt2024 | neuroimaging | feature selection on all data | inflated | attention problems: from "chance-level (r = 0.01)" to "moderate (r = 0.48)" |
| wen2020 | Alzheimer's imaging | several, across the literature | inflated | more than half of the surveyed papers may have leaked |
| horn2025 | drug discovery | near-duplicate protein–ligand complexes across splits | inflated | near-duplicates for "49% of all CASF complexes" |
| wallach2018 | drug discovery | ligand benchmarks reward memorization | inflated | not reported in the captured abstract |
| barz2020 | vision | test images duplicated in training | benign | "3.3% and 10%" of CIFAR-10 and CIFAR-100 test images |
| rosset2010 | medical competition | patient ID predicted the label | benign | not verified (capture is the raw PDF) |
| sainz2023 | NLP | LLM trained on the benchmark's test split | inflated | extent "unknown"; "wrong scientific conclusions being published" |
| riddell2024 | code generation | benchmark solutions in the training corpus | inflated | models do "significantly better" where similar solutions were seen in training |
| cobbe2019 | reinforcement learning | same environments for training and testing | inflated | agents "overfit to surprisingly large training sets" |
| zhang2018 | reinforcement learning | no held-out environments | inflated | agents optimal in training had "drastically different test performance" |
| wiecki2016 | finance | strategies tuned on the backtest window | costly | backtest Sharpe ratio predicts live results with "R² < 0.025"; more backtesting, larger gap |
| harvey2016 | finance | hundreds of factors tested on the same data | inflated | 316 factors; a new one needs t > 3.0 |
| hou2020 | finance | the same | inflated | 65% of 452 anomalies fail at t = 1.96; 82% at 2.78 |
| mclean2016 | finance | the same; publication as the holdout | inflated | returns 26% lower out of sample, 58% lower after publication |
| carhart2002 | finance | survivorship: dead funds missing | inflated | 0.07% to 1% per year |
| glasserman2023 | finance | language model trained on the period it is tested on | inflated | not reported here |
| schratz2019 | ecology | random split of spatially dependent samples | inflated | AUROC overestimated by 0.167 (24%) and 0.213 (30%) |
| wood2008 | clinical trials | unblinded outcome assessment | inflated | ratio of odds ratios 0.75 (95% CI 0.61–0.93) for subjective outcomes |
| kaplan2015 | clinical trials | outcomes not fixed in advance | inflated | 17 of 30 trials (57%) showed benefit before registration; 2 of 25 (8%) after (not shown causal) |
| codeindex2026 | code search (this repo) | eval writer saw the answer | inflated | top-1 gain 0.48 → 0.65 when the draft writer saw the signature; 0.49 → 0.56 when it didn't. The request writers had read the functions in both runs, so neither is a clean score |
<!-- prettier-ignore-end -->

## Related failures that a held-out test does not catch alone

<!-- prettier-ignore-start -->
| Key | Field | Cause | Severity | Figure |
| --- | --- | --- | --- | --- |
| baggerly2009 | oncology trials | indexing errors, reversed labels, duplicated samples | catastrophic | 84 of 122 test samples distinct; trials enrolled patients (count not captured) |
| homebuying2021 | real estate | a home-buying company's pricing model under market shift | catastrophic | inventory write-down in its 2021 Q3 10-Q (extract only) |
| wong2021 | hospital sepsis | a deployed model, validated externally | costly | AUC 0.63 at an outside hospital; harm not quantified in a captured source |
| roberts2021 | COVID-19 imaging | many pitfalls; no single mechanism verified | costly | no model fit for clinical use |
| wynants2020 | COVID-19 models | high risk of bias | costly | all 66 models rated high risk of bias |
| degrave2021 | COVID-19 imaging | shortcut learning on confounders | inflated | not reported here |
| recht2019 | vision | distribution shift, not test-set reuse | benign | accuracy drops of 3–15% (CIFAR-10) and 11–14% (ImageNet) |
<!-- prettier-ignore-end -->

## Sources

Venue details marked "verify" were written from memory or a search result, not from a capture.

- ambroise2002: Ambroise & McLachlan (2002). Selection bias in gene extraction on the basis of microarray
  gene-expression data. PNAS 99(10), 6562–6566. https://doi.org/10.1073/pnas.102102699
- baggerly2009: Baggerly & Coombes (2009). Deriving chemosensitivity from cell lines. Ann. Appl. Stat. 3(4), 1309–1334.
  https://doi.org/10.1214/09-AOAS291
- barz2020: Barz & Denzler (2020). Do we train on test data? Purging CIFAR of near-duplicates. J. Imaging 6(6), 41.
  https://doi.org/10.3390/jimaging6060041
- bussola2019: Bussola et al. AI slipping on tiles: data leakage in digital pathology. https://arxiv.org/abs/1909.06539
- carhart2002: Carhart, Carpenter, Lynch & Musto (2002). Mutual fund survivorship. Rev. Financ. Stud. 15(5).
  https://pages.stern.nyu.edu/~jcarpen0/pdfs/CarhartCarpenterLynchMusto.pdf
- cobbe2019: Cobbe et al. (2019). Quantifying generalization in reinforcement learning. https://arxiv.org/abs/1812.02341
- codeindex2026: this repo, `skills/code-index/docs/evaluation.md`.
- degrave2021: DeGrave, Janizek & Lee (2021). AI for radiographic COVID-19 detection selects shortcuts over signal. Nat.
  Mach. Intell. (verify).
- dupuy2007: Dupuy & Simon (2007). Critical review of published microarray studies for cancer outcome. J. Natl Cancer
  Inst. 99(2), 147–157. https://doi.org/10.1093/jnci/djk018
- glasserman2023: Glasserman & Lin (2023). arXiv preprint on look-ahead bias in language-model stock return predictions.
  https://doi.org/10.48550/arXiv.2309.17322
- harvey2016: Harvey, Liu & Zhu (2016). ...and the cross-section of expected returns. Rev. Financ. Stud. 29(1).
  https://people.duke.edu/~charvey/Research/Published_Papers/P118_and_the_cross.PDF
- homebuying2021: a home-buying company's Form 10-Q, quarter ended 2021-09-30.
  https://www.sec.gov/Archives/edgar/data/1617640/000161764021000087/z-20210930.htm
- horn2025: (authors: verify) (2025). Resolving data bias improves generalization in binding affinity prediction. Nat.
  Mach. Intell. https://doi.org/10.1038/s42256-025-01124-5
- hou2020: Hou, Xue & Zhang (2020). Replicating anomalies. Rev. Financ. Stud. 33(5).
  https://global-q.org/uploads/1/2/2/6/122679606/houxuezhang2020rfs.pdf
- kaplan2015: Kaplan & Irvin (2015). Likelihood of null effects of large NHLBI clinical trials has increased over time.
  PLoS ONE 10(8), e0132382. https://doi.org/10.1371/journal.pone.0132382
- kapoor2023: Kapoor & Narayanan (2023). Leakage and the reproducibility crisis in machine-learning-based science.
  Patterns (verify). https://doi.org/10.48550/arXiv.2207.07048
- kaufman2011: Kaufman, Rosset & Perlich (2011). Leakage in data mining: formulation, detection, and avoidance. KDD '11,
  556–563. https://doi.org/10.1145/2020408.2020496
- mclean2016: McLean & Pontiff (2016). Does academic research destroy stock return predictability? J. Finance 71(1).
  https://doi.org/10.1111/jofi.12365 (DOI from a search result)
- recht2019: Recht, Roelofs, Schmidt & Shankar (2019). Do ImageNet classifiers generalize to ImageNet?
  https://doi.org/10.48550/arXiv.1902.10811
- riddell2024: Riddell, Ni & Cohan (2024). Quantifying contamination in evaluating code generation capabilities of
  language models. https://doi.org/10.48550/arXiv.2403.04811
- roberts2021: Roberts et al. (2021). Common pitfalls and recommendations for using machine learning to detect and
  prognosticate for COVID-19 using chest radiographs and CT scans. Nat. Mach. Intell. (verify).
  https://arxiv.org/abs/2008.06388
- rosenblatt2024: Rosenblatt et al. (2024). Data leakage inflates prediction performance in connectome-based machine
  learning models. Nat. Commun. 15, 1829. https://doi.org/10.1038/s41467-024-46150-w
- rosset2010: Rosset, Perlich, Świrszcz, Melville & Liu (2010). Medical data mining: insights from winning two
  competitions. Data Min. Knowl. Discov. 20(3) (verify).
  https://www.prem-melville.com/publications/medical-mining-dmkd09.pdf
- sainz2023: Sainz et al. (2023). NLP evaluation in trouble: on the need to measure LLM data contamination for each
  benchmark. https://doi.org/10.48550/arXiv.2310.18018
- schratz2019: Schratz et al. (2019). Performance evaluation and hyperparameter tuning of statistical and
  machine-learning models using spatial data. https://arxiv.org/abs/1803.11266
- varma2006: Varma & Simon (2006). Bias in error estimation when using cross-validation for model selection. BMC
  Bioinformatics 7, 91. https://doi.org/10.1186/1471-2105-7-91
- wallach2018: Wallach & Heifets (2018). Most ligand-based classification benchmarks reward memorization rather than
  generalization. J. Chem. Inf. Model. 58(5), 916–932. https://doi.org/10.1021/acs.jcim.7b00403
- wen2020: Wen et al. (2020). Convolutional neural networks for classification of Alzheimer's disease: overview and
  reproducible evaluation. Med. Image Anal. (verify). https://arxiv.org/abs/1904.07773
- wiecki2016: Wiecki, Campbell, Lent & Stauth (2016). All that glitters is not gold: comparing backtest and
  out-of-sample performance on a large cohort of trading algorithms. J. Investing 25(3).
  http://ssrn.com/abstract=2745220
- wong2021: Wong et al. (2021). External validation of a widely implemented proprietary sepsis prediction model in
  hospitalized patients. JAMA Intern. Med. (verify).
- wood2008: Wood et al. (2008). Empirical evidence of bias in treatment effect estimates in controlled trials with
  different interventions and outcomes. BMJ 336, 601–605 (authors: verify). https://doi.org/10.1136/bmj.39465.451748.AD
- wynants2020: Wynants et al. (2020). Prediction models for diagnosis and prognosis of covid-19. BMJ 369, m1328
  (verify).
- xiao2026: Xiao & Cheng (2026). Contamination inflates scores but rarely reorders large language model leaderboards.
  Preprint; abstract only. https://arxiv.org/abs/2609.02899
- yagis2021: Yagis et al. (2021). Effect of data leakage in brain MRI classification using 2D convolutional neural
  networks. Sci. Rep. 11, 22544. https://doi.org/10.1038/s41598-021-01681-w
- zhang2018: Zhang, Vinyals, Munos & Bengio (2018). A study on overfitting in deep reinforcement learning.
  https://arxiv.org/abs/1804.06893
