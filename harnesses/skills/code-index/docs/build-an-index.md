---
audience:
  role: the dotfiles owner, or an agent working for them, standing up a code index on a new machine or for a new repo
  situation: a machine with the dotfiles cloned, and a codebase that agents and people should be able to query
  knows: conda via crun, make, git, Podman basics, what an embedding is
  needs: the order of the steps, the check after each, and what goes wrong at each
  task: get from nothing to an index that answers search, gate, callers and impact
  conditions: terminal, unhurried; some steps download about 1.2 GB
  limits: unknown
  register: technical reference
  vocabulary: TEI (Text Embeddings Inference), Chroma, gate, facet, reranker; defined at first use
---

# Building a queryable code index

A queryable index is three things on one machine: shared services that turn text into vectors and store them, a SQLite
graph of the repo's code, and the vectors for that code. Machine setup (steps 1–4) happens once. Repo setup (steps 5–10)
happens once per repo, and step 9 again after every change worth searching. Each step ends with a check; don't start the
next step until it passes.

Why each piece was chosen, with the measurements: [decisions.md](decisions.md). How to measure a change to the search
without fooling yourself: [evaluation.md](evaluation.md).

## Machine setup, once

1. **Build the conda environment.** Clone the `code-index` repo beside the dotfiles repo. In the dotfiles repo, run
   `make sync`, then `make code-index-package`. The first installs the Chroma client, the Hugging Face hub client used
   for model downloads, and the test tools. The second builds and installs the `code-index` package from
   `../code-index`; run it again after `make env` or a change to the package. If the clone is somewhere else, add
   `CODE_INDEX_REPO=<path>` to every `make code-index-*` command.

   Check: `~/.config/harnesses/scripts/crun code-index --help` lists the subcommands, and
   `~/.config/harnesses/scripts/crun pytest ../code-index/tests -q` passes.

   Don't rebuild the environment while a build or an evaluation is running. `make env` moves the old environment aside
   before building the new one, so files vanish under the running process. An evaluation crashed this way on 2026-12-20,
   and the interrupted rebuild left an empty `.conda/dev` beside the old `.conda/dev.bak`.

2. **Install rootless Podman** with systemd user units (Quadlet). Rootless matters: access to a root Docker daemon is
   effectively root on the machine.

   Check: `podman info` runs without `sudo`.

   An agent's sandbox cannot start Podman containers, so steps 3 and 4 are run by the person, not the agent.

3. **Check the settings** in `../code-index/src/code_index/resources/embedding.env`: the embedding model and reranker,
   each pinned to a commit, the three ports, and the gate thresholds. A model id without a pinned revision is refused,
   because a branch can move under it. A threshold holds for one model only; change a model and re-measure its threshold
   ([evaluation.md](evaluation.md), rule CI3).

4. **Download the models and start the services.**

   ```bash
   make code-index-install   # downloads both models (about 600 MB each), then writes the units
   make code-index-up        # starts Chroma, the embedder and the reranker; they also start at every login
   make code-index-status
   ```

   `code-index-install` shows a byte progress bar per file. With the models already in `~/.cache/code-index/tei`, it
   checks them and downloads nothing. To fetch them alone: `make code-index-models`.

   Check: `make code-index-status` prints `chroma: answering`, `embed: answering` and `rerank: answering`.

   | Service  | Port | Serves                                                                            |
   | -------- | ---- | --------------------------------------------------------------------------------- |
   | Chroma   | 8765 | the vector database, one per repo                                                 |
   | embedder | 8766 | TEI (Text Embeddings Inference) with the embedding model                          |
   | reranker | 8767 | TEI with the reranker, a model that reads the query beside each result to rescore |

   The reranker is optional. Without it, search keeps its earlier order and `gate` prints `reranker: unavailable`.

   `not answering` for a minute after the first start is normal: TEI is loading the model. If it lasts, read
   `make code-index-logs`.

## Repo setup, per repo

5. **Decide what gets indexed and where the index lives.** The index always lives in `<repo>/.harness/code-index/`
   (gitignored). For your own repo, list the folders in `pyproject.toml`:

   ```toml
   [tool.code-index.collections]
   harnesses = "harnesses"
   ```

   Without the table, the whole source folder becomes one collection. For a third-party clone, nothing outside
   `.harness/` is ever written: no docstrings added to its files, no config added to its `pyproject.toml`.

6. **Create the index folder** with its default config:

   ```bash
   ~/.config/harnesses/scripts/crun code-index init --repo <repo>
   ```

   Check: `<repo>/.harness/code-index/index_config.json` exists.

   `init` keeps a config already there. The folder holds data only; the code comes from the package, so updating the
   package updates every index. An index from before the package still holds script copies: `code-index refresh` deletes
   them and keeps the data. Never delete the folder: it holds `code_graph.db`, and with it every generated docstring
   (step 8).

7. **Check the patterns** in `<repo>/.harness/code-index/index_config.json`:

   - `exclude_patterns`: files never read (build output, virtual environments). An older config may hold `**/.*/**`,
     which drops everything under a folder such as `.config/`: remove that line.
   - `embed_exclude`: files kept in the graph but never embedded. Tests are here by default, so `callers` and `impact`
     still see tests, but no search returns a test in place of the code it tests.
   - `docgen_exclude`: files that get no generated docstrings.

8. **Give every definition a docstring.** Search matches requests written in plain words, and a docstring is the plain
   words a function has. In your own repos the style gates require docstrings on every package, module, class, function
   and method. For a third-party clone, `code-index docgen` stores model-written docstrings in `code_graph.db` instead
   of the source:

   ```bash
   Q="$HOME/.config/harnesses/scripts/crun code-index"
   $Q docgen prepare   # writes docgen/batch-NNN.json
   # a model answers each batch in docgen/batch-NNN.out.json
   $Q docgen ingest    # stores the answers, deletes the answered batches
   $Q docgen status    # repeat prepare → answer → ingest until nothing describable is missing
   ```

   Generated docstrings are marked `(generated)` and embedded under their own facet (`docstring:generated`), so they
   stay distinguishable from the author's.

9. **Build.** From the repo root:

   ```bash
   ~/.config/harnesses/scripts/crun code-index build
   ```

   `--resume` continues an interrupted build. A rebuild embeds only what changed: each entry's vector is reused when its
   text hashes the same. On conda, a rebuild that reused all 6,837 vectors took 3.6 minutes.

10. **Verify.**

    ```bash
    sqlite3 -readonly .harness/code-index/code_graph.db 'SELECT COUNT(*) FROM current_entities;'
    Q="$HOME/.config/harnesses/scripts/crun code-index"
    $Q stats
    $Q search "<a behavior you know exists>" -n 5
    ```

    Check: the count is above zero, and the function you had in mind is among the five results. To see the graph, run
    `$Q export`, which writes `.harness/code-index/viz/index.html`.

11. **Add the GitHub history** (optional), so an answer can cite the issue or PR behind the code. In the dotfiles repo,
    `.harness/scripts/fetch_history.sh OWNER/REPO` downloads it. Then:

    ```bash
    $Q history build --history-dir <dotfiles>/.harness/code-index/history/OWNER-REPO
    $Q history embed
    ```

    `embed` can be stopped and run again. On conda, `build` took 6 minutes, and the first 500 of 11,650 texts took 9
    minutes with the laptop in power-saver mode. Check: `$Q ask "<a question>"` lists threads under a function.

## Using the index

**Agents, before writing code**, run the gate with the signature they are about to write. The `code-index` skill holds
the procedure:

```bash
$Q gate "compute the sha256 checksum of a downloaded file" --signature "def file_digest(path: str) -> str"
```

It prints a verdict, the five closest functions, and the three modules a new function most likely belongs in. Read the
refs whatever the verdict says: the verdict is only a threshold on their scores ([evaluation.md](evaluation.md)).

**Agents, before changing code**, run `callers <name>` and `impact <name>` to see what a change reaches.

**People asking about the code** ask an agent, which follows the `code-chat` skill. It starts with `ask`, which gathers
functions with their source, callers and errors, and looks further with `search --flat` (every level, plus Markdown and
other text files), `ancestors` and `callers`. There is no separate chat interface; the agent is the interface.

**After changes**, rebuild (step 9); `$Q changes 7d` shows what changed.

## What has gone wrong before

<!-- prettier-ignore-start -->
| Symptom | Cause | Fix |
| --- | --- | --- |
| `rerank: not answering` for minutes after the first start | TEI was downloading the model silently | `make code-index-models` before starting; it shows progress |
| Searches return tests instead of the code they test | The builder ignored `exclude_patterns`, so tests were embedded | Fixed; tests now sit in `embed_exclude` |
| An evaluation crashed with `FileNotFoundError` in `ssl` | `make sync` rebuilt the environment underneath the running process | Don't rebuild the environment during a run (step 1) |
| `.conda/dev` is empty and `.conda/dev.bak` exists | `make env` was interrupted after moving the old environment aside | Run `make env` again, or move `.conda/dev.bak` back |
| Vectors from a local model don't match the index | Vectors from different runtimes differ, even for the same model | All vectors come from TEI; there is no local fallback |
| `callers` lists a test's `print` as the target of every `print()` | Calls linked to any function whose name ended the same way, and a rebuild kept the old links | Fixed on 2026-12-22; run `code-index build` once in each repo |
| `attempt to write a readonly database` (code 1032) or `unable to open database file` (code 14) from Chroma | The dotfiles folder was removed and restored while Chroma ran, so it kept the removed `chroma_db` open | `systemctl --user restart code-index-chroma.service`. Newer vectors live only in the running server: while it still answers, first save them with `.harness/scripts/rescue_chroma.py`, then load them with `restore_chroma.py` |
| No search finds code in a folder such as `_private/` or `_pytest/` | The builder skipped every path with a leading underscore | Fixed on 2026-12-22: only hidden paths, `__pycache__`, `_build` and `_vendor` are skipped. Run `code-index build` once in each repo |
| `changes` never lists removed code, and moved functions appear twice | Rows of code that had left the repo stayed current | Fixed on 2026-12-22. A removal carries the commit of the first build that noticed it, so removals from before then share one date |
| `gate` says `no-match` for code that exists, after a model change | The threshold belonged to the old model (0.8 missed 93% with the new one) | Re-measure the threshold for the new model ([evaluation.md](evaluation.md)) |
<!-- prettier-ignore-end -->
