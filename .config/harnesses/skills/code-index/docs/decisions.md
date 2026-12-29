---
audience:
  role: the dotfiles owner, or an agent working for them, deciding whether a choice in the code index still holds
  situation: a new model, a new machine, or a search result that looks wrong
  knows: the steps in build-an-index.md, embeddings, cosine similarity
  needs: what was chosen, the evidence, and what would reopen each choice
  task: keep or reopen a choice
  conditions: unhurried
  limits: unknown
  register: technical reference
  vocabulary: TEI, CoIR, RRF, BM25, cross-encoder, AUROC; defined at first use
---

# Code index decisions and the evidence for them

The code index pairs a SQLite graph of the code with vectors from one shared embedding model,
`Alibaba-NLP/gte-modernbert-base`, and rescores the best results with a cross-encoder from the same family. Each choice
below was measured on conda's source, as the evidence table beside it shows. Choices measured before 2026-12-20 on mined
queries were not re-measured on a gold set; each such case says so. Scores from the gold sets written on 2026-12-20 are
withdrawn, because the request writers had read the answers; each choice that rested on them says so. Measurement rules:
[evaluation.md](evaluation.md).

## Storage and services

<!-- prettier-ignore-start -->
| Choice | Why |
| --- | --- |
| Graph in SQLite, vectors in Chroma | Calls, inheritance and type use are relations a graph answers exactly (`callers`, `impact`); meaning is what vectors answer. Both use the same entity id |
| One shared TEI (Text Embeddings Inference) service | Agent sessions share one loaded model, and every vector comes from one runtime. Vectors from different runtimes differ even for the same model [S6]: no local fallback |
| Rootless Podman with Quadlet units, not Docker | Access to a root Docker daemon is effectively root. Chroma 1.5.9 [S8] and TEI `cpu-1.10` [S7] are pinned by version and image digest |
| Models pinned to a commit, downloaded before services start | A branch can move under a name; TEI's own first-start download is silent |
<!-- prettier-ignore-end -->

Reopen when: a second machine needs the same index (see the package plan, Task 9: a portable index), or a GPU arrives
(set `MODEL_WEIGHTS` to the safetensors file, since CPU images load the ONNX export).

## Embedding model

**Chosen:** `Alibaba-NLP/gte-modernbert-base` at `e7f32e3c00f91d699e8c43b53106206bcc72bb22` [S1].

Shortlist gates, from model cards and repos at a pinned commit:

- license open for any use;
- no remote code that fetches unpinned files;
- a context long enough for whole function bodies;
- served by TEI on CPU.

| Excluded                                                                   | Gate                                                                    |
| -------------------------------------------------------------------------- | ----------------------------------------------------------------------- |
| `Salesforce/SFR-Embedding-Code-400M_R`, `jinaai/jina-code-embeddings-0.5b` | non-commercial license (CC-BY-NC-4.0)                                   |
| `nomic-ai/nomic-embed-code`                                                | 7.07B parameters, not viable on CPU                                     |
| `jinaai/jina-embeddings-v2-base-code`                                      | remote code fetches an unpinned tokenizer; its code repo has no license |
| `nomic-ai/CodeRankEmbed`                                                   | its remote code calls a function that transformers 5.23 removed         |
| `sentence-transformers/all-MiniLM-L6-v2` (the old model)                   | 256-token context: 31% of conda's entries were cut off                  |

Measured on conda (2,627 functions; queries: 226 commit subjects, 300 docstrings with the docstring removed from the
indexed text, 300 tests). Quality is the mean of Recall@5 and MRR over the three query sets; the score weighs quality
35, coverage 15, warm query 15, cold start 10, memory 10, build time 5, vector size 5.

| Candidate                            | Score | Quality | Query ms | Load s | MB    |
| ------------------------------------ | ----- | ------- | -------- | ------ | ----- |
| gte-modernbert-base, split layout    | 0.864 | 0.66    | 134      | 1.2    | 946   |
| gte-modernbert-base, combined layout | 0.867 | 0.57    | 132      | 1.2    | 946   |
| granite-embedding-english-r2         | 0.832 | 0.68    | 131      | 6.8    | 964   |
| voyage-4-nano                        | 0.691 | 0.74    | 254      | 14.1   | 1,879 |
| Qwen3-Embedding-0.6B                 | 0.610 | 0.71    | 630      | 18.0   | 2,766 |
| all-MiniLM-L6-v2 (old, gated)        | —     | 0.58    | 24       | 0.6    | 472   |

voyage-4-nano had the best quality (+12%) at twice the query time and memory. With cold start and memory weighted to
zero, gte split still led, 0.83 to 0.79. Public code-retrieval scores (CoIR) only shortlisted: Qwen3 had the best public
score (75.0) and was slower here without being better.

Reopen when: a candidate passes the gates with better quality at similar speed. Re-measure on the issue gold set, not
only on the mined queries above, which predate it.

## What gets embedded

<!-- prettier-ignore-start -->
| Embedded | Why |
| --- | --- |
| Each function twice: its docstring, and its whole body without it (`facet`) | A function ranks by its better match. Whole bodies beat a 500-character cut: commit-query MRR (mean reciprocal rank) 0.27 → 0.40, test-query 0.56 → 0.68 |
| Packages and modules, as their docstrings | Search can suggest where a new function belongs |
| A docstring for every definition | Requests are plain words, and a docstring is a function's plain words. Third-party code gets model-written docstrings in a side table, never in its files |
| No tests; they stay in the graph only | Embedded tests outranked the code they test. Removing them raised top-1 on commit queries from 0.335 to 0.40; `callers` and `impact` still see tests |
<!-- prettier-ignore-end -->

## Search stages

**Withdrawn numbers.** These choices were made on the 2026-12-20 gold set, whose request writers had read the functions
they were scored against. The scores below only record what the choice rested on; don't quote them as accuracy. Current
numbers: [evaluation.md](evaluation.md). Each stage's effect on the withdrawn set (150 reported cases):

| Stage                                                                                                                                                | Top 1 | Top 5 |
| ---------------------------------------------------------------------------------------------------------------------------------------------------- | ----- | ----- |
| Dense: the 50 nearest by meaning                                                                                                                     | 0.41  | 0.69  |
| + propagation: a function's score adds 0.1 × its module's and 0.1 × its package's similarity                                                         | 0.41  | 0.65  |
| + lexical: BM25 word matching over names, signatures and docstrings, fused by RRF (reciprocal-rank fusion, k = 60) into the pool and the final order | 0.49  | 0.71  |
| + draft signature in front of the query                                                                                                              | 0.56  | 0.80  |
| + reranker over the top 10                                                                                                                           | 0.61  | 0.84  |

Lexical search is the word-level complement to the sentence-level embedding. It counts only because it votes on the
final order, not only on who enters the pool ([evaluation.md](evaluation.md), CI1).

Propagation helped a great deal on mined test queries (MRR 0.148 → 0.564), but those were measured with tests embedded,
which HO3 rules out. On the withdrawn set it showed no gain at top-1, and no weight from 0 to 0.25 stood out, so the
weights stay at 0.1 / 0.1. Reopen when a larger gold set can tell them apart.

What the draft signature adds is not measured. Both earlier figures (0.17, then 0.07 at top-1) came from leaked sets,
and issues carry no signature to test with.

## Reranker

**Chosen:** `Alibaba-NLP/gte-reranker-modernbert-base` at `f7481e6055501a30fb19d090657df9ec1f79ab2c` [S2], on its own
TEI service.

A cross-encoder reads the query and one candidate together, which a vector comparison cannot. Candidates had to be open
for any use, run no remote code, and be a TEI-supported reranker architecture [S3].

| Model                                               | Verdict                                                                        |
| --------------------------------------------------- | ------------------------------------------------------------------------------ |
| `Alibaba-NLP/gte-reranker-modernbert-base`          | chosen: only one with a published code-retrieval score (CoIR 79.99) [S2]       |
| `ibm-granite/granite-embedding-reranker-english-r2` | runner-up: tied on its own maker's benchmark table; open score complaints [S4] |
| `BAAI/bge-reranker-base`, `-large`, `-v2-m3`        | eligible; no code evidence, 512 tokens or 4× the compute                       |
| `cross-encoder/ms-marco-MiniLM-L6-v2`               | fast baseline only; trained on web search                                      |
| `jinaai/jina-reranker-v2-base-multilingual`         | excluded: non-commercial license and remote code                               |
| `mixedbread-ai/mxbai-rerank-base-v1`                | excluded: architecture TEI does not serve                                      |
| `Qwen/Qwen3-Reranker-0.6B`                          | excluded: TEI does not serve it as a reranker                                  |

The chosen reranker shares the embedder's family and tokenizer. The accuracy it was adopted on (top-1 from 0.56 to 0.61
over the top 10) comes from the withdrawn set; [evaluation.md](evaluation.md) has the current numbers.

Cost on CPU, timed on the installed service: 2.1 s for 10 candidates, 4.1 s for 20, 6.1 s for 30, 10.2 s for 50. A
search over the top 30 took a median 16 s, so `RERANK_POOL` is 10. `RERANK_GATE_SCORE` is 0.89, chosen on the withdrawn
set and so provisional.

Reopen when: a GPU arrives (the pool can grow), or a reranker with a published code score passes the gates.

## The gate's verdict

The gate says `similar` when the best of its five refs reaches a threshold: the rerank score when the reranker ran,
otherwise the ref's own similarity. Of the statistics tried on mined queries, own similarity separated right from wrong
best (AUROC, area under the ROC curve, 0.62; chance is 0.5). A score boosted by propagation did worse (0.59), and the
margin over the runner-up fell below chance (0.36): a result far ahead of the rest is more often a near-namesake than
the answer.

No threshold separates "this exists" from "a neighbor exists" well. So `similar` means "read these refs before writing",
and the refs matter more than the verdict. Thresholds sit beside their model pins in `embedding.env` because each
belongs to one model (CI3).

## Sources

<!-- prettier-ignore-start -->
| ID | Source |
| --- | --- |
| S1 | [gte-modernbert-base model card at the pinned commit](https://huggingface.co/Alibaba-NLP/gte-modernbert-base/raw/e7f32e3c00f91d699e8c43b53106206bcc72bb22/README.md), vendor |
| S2 | [gte-reranker-modernbert-base model card at the pinned commit](https://huggingface.co/Alibaba-NLP/gte-reranker-modernbert-base/raw/f7481e6055501a30fb19d090657df9ec1f79ab2c/README.md), vendor |
| S3 | [TEI supported models, v1.10.1](https://raw.githubusercontent.com/huggingface/text-embeddings-inference/v1.10.1/docs/source/en/supported_models.md) |
| S4 | [granite-embedding-reranker-english-r2 discussion #5: "Reranker scores aren't as expected"](https://huggingface.co/api/models/ibm-granite/granite-embedding-reranker-english-r2/discussions/5) |
| S5 | [MTEB results repository](https://github.com/embeddings-benchmark/results), for the CoIR averages |
| S6 | [Qwen3-Embedding-0.6B discussion #60: vectors drift across runtimes](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B/discussions/60) |
| S7 | [TEI releases](https://github.com/huggingface/text-embeddings-inference/releases) |
| S8 | [Chroma 1.5.9 Dockerfile](https://raw.githubusercontent.com/chroma-core/chroma/1.5.9/Dockerfile) |
<!-- prettier-ignore-end -->

Captures of every source, and the raw evaluation reports, are in the dotfiles repo's `.harness/research/2026-12-17/` and
`2026-12-19/`, which are not tracked.
