ENV ?= dev

# Paths derived from ENV
SHELL := /bin/bash
PREFIX := ./.conda/$(ENV)
ifeq ($(ENV),dev)
  LOCK := $(or $(firstword $(wildcard $(shell echo conda-lock.y{,a}ml))),conda-lock.yaml)
  SPEC := $(or $(firstword $(wildcard $(shell echo environment.y{,a}ml))),environment.yaml)
else
  LOCK := $(or $(firstword $(wildcard $(shell echo conda-lock-$(ENV).y{,a}ml))),conda-lock-$(ENV).yaml)
  SPEC := $(or $(firstword $(wildcard $(shell echo environment-$(ENV).y{,a}ml))),environment-$(ENV).yaml)
endif

export CONDARC := $(CURDIR)/.condarc

# Shared code-index services: rootless Podman containers run as systemd user units (Quadlet); settings in embedding.env
# Unit templates and embedding.env ship as the package's resources, so the pins match the client that reads them
# code-index is a separate repo, cloned beside this one; override with `make CODE_INDEX_REPO=<path> ...`
CODE_INDEX_REPO ?= $(abspath $(CURDIR)/../code-index)
CODE_INDEX_SERVICES := $(CODE_INDEX_REPO)/src/code_index/resources
CODE_INDEX_UNITS := code-index-chroma code-index-embed code-index-rerank
CODE_INDEX_DATA := $(CURDIR)/.harness/code-index/chroma_db
EMBED_CACHE := $(HOME)/.cache/code-index/tei

CODE_INDEX_CHANNEL := $(CURDIR)/.conda/conda-bld

.PHONY: help env lock sync update clean code-index-package code-index-models code-index-install code-index-up \
	code-index-down code-index-status code-index-logs code-index-repo
.DEFAULT_GOAL := help

help:
	@echo "Requires conda 26.5+ (built-in lockfiles)."
	@echo ""
	@echo "Usage:"
	@echo "  make env [ENV=name]    rebuild ./.conda/<name> from lockfile"
	@echo "  make lock [ENV=name]   sync environment and regenerate lockfile"
	@echo "  make sync [ENV=name]   auto-update lock and env if stale"
	@echo "  make update [ENV=name] force regenerate lock and rebuild env"
	@echo "  make clean [ENV=name]  delete ./.conda/<name>"
	@echo "  make code-index-package build the code-index conda package and install it into ./.conda/<name>"
	@echo "  make code-index-models  download the embedding + reranker models (~600 MB each), with progress"
	@echo "  make code-index-install download the models, then write the Chroma, embedding + reranker Podman units"
	@echo "  make code-index-up      start all three; they also start at every login"
	@echo "  make code-index-down    stop them; the vectors stay in .harness/code-index/chroma_db"
	@echo "  make code-index-status  show the three units and whether each answers"
	@echo "  make code-index-logs    follow the three units' logs"
	@echo ""
	@echo "Examples:"
	@echo "  make env               # build dev environment"
	@echo "  make env ENV=lint      # build lint environment"
	@echo "  make update            # force refresh lock + env (no cd needed)"

# The old env is moved aside, not deleted, until the new one is built: a failed build moves it back. Moving the new env
# into place instead would break it, because conda writes the prefix path into scripts and shebangs.
env:
	@mkdir -p ./.conda && echo '**/*' > ./.conda/.gitignore
	@if [ -e $(PREFIX) ]; then rm -rf $(PREFIX).bak && mv $(PREFIX) $(PREFIX).bak; fi
	@if { \
		if [ -f $(LOCK) ]; then \
			conda create --yes --prefix $(PREFIX) --file $(LOCK); \
		else \
			echo "No $(LOCK) yet; solving from $(SPEC). Run 'make lock' and commit it."; \
			conda env create --yes --prefix $(PREFIX) -f $(SPEC); \
		fi && \
		if compgen -G 'src/*/' >/dev/null; then \
			conda pypi install --yes --prefix $(PREFIX) --editable .; \
		fi; \
	}; then \
		rm -rf $(PREFIX).bak; \
	else \
		echo "Environment build failed; restoring the previous $(PREFIX)."; \
		rm -rf $(PREFIX); \
		if [ -e $(PREFIX).bak ]; then mv $(PREFIX).bak $(PREFIX); fi; \
		exit 1; \
	fi

lock:
	@if [ -d $(PREFIX)/conda-meta ]; then \
		conda env update --prefix $(PREFIX) -f $(SPEC) --prune; \
	else \
		conda env create --yes --prefix $(PREFIX) -f $(SPEC); \
	fi
	# Platforms come from export_platforms in .condarc
	conda export --prefix $(PREFIX) --file $(LOCK)
	@echo "Updated $(LOCK). Commit it together with $(SPEC)."

sync:
	@if [ -f $(SPEC) ]; then \
		if [ ! -f $(LOCK) ] || [ $(SPEC) -nt $(LOCK) ]; then \
			echo "Lockfile stale, regenerating..."; \
			$(MAKE) lock; \
		fi; \
	fi
	@if [ ! -d $(PREFIX)/conda-meta ] || [ $(LOCK) -nt $(PREFIX)/conda-meta/history ]; then \
		echo "Environment stale, rebuilding..."; \
		$(MAKE) env; \
	else \
		echo "Environment up to date."; \
	fi

update:
	$(MAKE) lock
	$(MAKE) env

clean:
	rm -rf $(PREFIX)

code-index-repo:
	@test -f $(CODE_INDEX_REPO)/conda.recipe/meta.yaml || { \
		echo "code-index repo not found at $(CODE_INDEX_REPO)."; \
		echo "Clone it there, or run: make CODE_INDEX_REPO=<path> <target>"; exit 1; }

# Separate from env, so a failed package build or install leaves the environment as it was. A rebuilt environment
# starts without code-index: run this again after `make env`
code-index-package: code-index-repo
	$(HOME)/.config/harnesses/scripts/crun conda-build $(CODE_INDEX_REPO)/conda.recipe --croot $(CODE_INDEX_CHANNEL)
	$(HOME)/.config/harnesses/scripts/crun conda install --yes --force-reinstall --prefix $(PREFIX) \
		"file://$(CODE_INDEX_CHANNEL)::code-index"

# Fetched here, not by TEI on first start: TEI downloads silently and the services only report "not answering"
code-index-models: code-index-repo
	@mkdir -p $(EMBED_CACHE)
	$(HOME)/.config/harnesses/scripts/crun python $(HOME)/.config/harnesses/scripts/download_code_index_models.py \
		--cache-dir $(EMBED_CACHE) --env $(CODE_INDEX_SERVICES)/embedding.env

# Renders the package's unit templates with embedding.env and the paths above; run it again after changing embedding.env
code-index-install: code-index-models
	$(HOME)/.config/harnesses/scripts/crun code-index services install \
		--chroma-data $(CODE_INDEX_DATA) --embed-cache $(EMBED_CACHE)

code-index-up:
	$(HOME)/.config/harnesses/scripts/crun code-index services up

code-index-down:
	$(HOME)/.config/harnesses/scripts/crun code-index services down

code-index-status:
	@systemctl --user --no-pager status $(addsuffix .service,$(CODE_INDEX_UNITS)) | grep -E '●|Active:' || true
	$(HOME)/.config/harnesses/scripts/crun code-index services doctor

code-index-logs:
	journalctl --user -f $(addprefix -u ,$(addsuffix .service,$(CODE_INDEX_UNITS)))
