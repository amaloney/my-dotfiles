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

.PHONY: help env lock sync update clean graph link snapshots report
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
	@echo "  make graph             build research/graph.html"
	@echo "  make link              symlink a shared paper into topics: make link PAPER=x.pdf TOPICS='a b'"
	@echo "  make report            write build/report.md (status and health checks)"
	@echo ""
	@echo "Examples:"
	@echo "  make env               # build dev environment"
	@echo "  make env ENV=lint      # build lint environment"
	@echo "  make update            # force refresh lock + env (no cd needed)"

env:
	@mkdir -p ./.conda && echo '**/*' > ./.conda/.gitignore
	rm -rf $(PREFIX)
	@if [ -f $(LOCK) ]; then \
		conda create --yes -p $(PREFIX) --file $(LOCK); \
	else \
		echo "No $(LOCK) yet; solving from $(SPEC). Run 'make lock' and commit it."; \
		conda env create --yes -p $(PREFIX) -f $(SPEC); \
	fi

lock:
	@if [ -d $(PREFIX)/conda-meta ]; then \
		conda env update -p $(PREFIX) -f $(SPEC) --prune; \
	else \
		conda env create --yes -p $(PREFIX) -f $(SPEC); \
	fi
	# Platforms come from export_platforms in .condarc
	conda export -p $(PREFIX) --file $(LOCK)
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

graph:
	python scripts/build_graph.py research -o research/graph.html

link:
	@test -n "$(PAPER)" && test -n "$(TOPICS)" || (echo "usage: make link PAPER=<file>.pdf TOPICS='topic1 topic2' [ADOPT=1]" && exit 1)
	python scripts/link_paper.py $(PAPER) $(foreach t,$(TOPICS),--topic $(t)) $(if $(ADOPT),--adopt)

snapshots:
	@echo "usage: python scripts/snapshot_source.py <url> --dir research/topics/<topic>/snapshots --log research/_meta --topic <topic> --note '<why>'"

report:
	python scripts/build_report.py research -o build/report.md --bib references.bib

.PHONY: reports
reports: ## Render reports/*.md to PDF (needs pandoc and Chrome)
	python scripts/render_reports.py reports
