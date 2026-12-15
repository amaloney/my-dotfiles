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

# Must match chromadb-client; keep in step with CHROMA_GIT_TAG in the code-index chroma_server.py
CHROMA_TAG := 1.5.9
# rust-toolchain.toml at that tag; newer rustc overflows the recursion limit in chroma-blockstore
CHROMA_RUST := 1.92.0

.PHONY: help env lock sync update clean chroma-install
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
	@echo "  make chroma-install    build the chroma vector DB server into ~/.cargo/bin"
	@echo ""
	@echo "Examples:"
	@echo "  make env               # build dev environment"
	@echo "  make env ENV=lint      # build lint environment"
	@echo "  make update            # force refresh lock + env (no cd needed)"

env:
	@mkdir -p ./.conda && echo '**/*' > ./.conda/.gitignore
	rm -rf $(PREFIX)
	@if [ -f $(LOCK) ]; then \
		conda create --yes --prefix $(PREFIX) --file $(LOCK); \
	else \
		echo "No $(LOCK) yet; solving from $(SPEC). Run 'make lock' and commit it."; \
		conda env create --yes --prefix $(PREFIX) -f $(SPEC); \
	fi
	@if compgen -G 'src/*/' >/dev/null; then \
		conda pypi install --yes --prefix $(PREFIX) --editable .; \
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

# chroma-cli is not on crates.io; protoc comes from the conda env (libprotobuf)
chroma-install:
	rustup toolchain install $(CHROMA_RUST) --profile minimal
	PROTOC=$(CURDIR)/$(PREFIX)/bin/protoc cargo +$(CHROMA_RUST) install --locked \
		--git https://github.com/chroma-core/chroma --tag $(CHROMA_TAG) chroma-cli
	@command -v chroma || echo "chroma built, but ~/.cargo/bin is not on PATH"
