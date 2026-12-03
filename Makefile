# Makefile for exploderino: run it in Docker or locally, and develop it.
# Run `make` (or `make help`) for the full list of targets, variables and examples.

.DEFAULT_GOAL := help

# ---------------------------------------------------------------------------
# Settings (override on the command line, e.g. `make explode FILE=a.docx RUNNER=local`)
# ---------------------------------------------------------------------------

RUNNER   ?= docker          # docker | local
IMAGE    ?= exploderino     # Docker image name
MOUNT    ?= $(CURDIR)       # Docker: directory mounted at /work; paths are relative to it
SBOM_DIR ?= sbom            # where the sbom targets write
SYFT_IMAGE ?= anchore/syft:v1.55.0  # sbom-image: Syft image, pinned for reproducible output

FILE     ?=                 # explode / verify: one or more documents
DIR      ?=                 # implode: one or more exploded directories
PATHS    ?=                 # auto: any mix of documents and exploded directories
ARGS     ?=                 # run: raw arguments passed straight to exploderino
OUT      ?=                 # -o: output directory or file (single input only)
FORCE    ?=                 # 1 = -f, overwrite existing output
RECURSIVE ?=                # 1 = -r, also explode embedded documents
NO_PRETTY ?=                # 1 = --no-pretty, keep XML byte-for-byte
MAX_SIZE ?=                 # --max-size BYTES, inflated-size limit (default 2 GiB)
JSON     ?=                 # 1 = --json, machine-readable results

# Make keeps trailing spaces before comments, so strip every setting
RUNNER    := $(strip $(RUNNER))
IMAGE     := $(strip $(IMAGE))
# MOUNT must reach Docker as an absolute path: expand ~ (zsh leaves it alone in make's
# arguments) and resolve relative folders. `override` applies this to command-line values too.
MOUNT_RAW := $(patsubst ~,$(HOME),$(patsubst ~/%,$(HOME)/%,$(strip $(MOUNT))))
override MOUNT := $(if $(filter /%,$(MOUNT_RAW)),$(MOUNT_RAW),$(CURDIR)/$(MOUNT_RAW))
SBOM_DIR  := $(strip $(SBOM_DIR))
SYFT_IMAGE := $(strip $(SYFT_IMAGE))

VERSION := $(shell sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)

# ---------------------------------------------------------------------------
# How to invoke exploderino
# ---------------------------------------------------------------------------

DOCKER_RUN := docker run --rm -u "$$(id -u):$$(id -g)" -v "$(MOUNT):/work"

ifeq ($(RUNNER),docker)
  ifneq ($(shell test -d "$(MOUNT)" && echo ok),ok)
    $(error MOUNT directory '$(MOUNT)' does not exist)
  endif
  EXPLODERINO := $(DOCKER_RUN) $(IMAGE)
  NEEDS_IMAGE := ensure-image
else ifeq ($(RUNNER),local)
  EXPLODERINO := uv run --extra ole exploderino
  NEEDS_IMAGE :=
else
  $(error RUNNER must be 'docker' or 'local', not '$(RUNNER)')
endif

# $(call on,VALUE) is true for any value except empty, 0, no, false and off
on = $(filter-out 0 no No NO false False FALSE off Off OFF,$(strip $(1)))

GLOBAL_FLAGS  = $(if $(call on,$(JSON)),--json)
OUT_FLAG      = $(if $(strip $(OUT)),-o "$(strip $(OUT))")
FORCE_FLAG    = $(if $(call on,$(FORCE)),-f)
SIZE_FLAG     = $(if $(strip $(MAX_SIZE)),--max-size $(strip $(MAX_SIZE)))
EXPLODE_FLAGS = $(OUT_FLAG) $(FORCE_FLAG) $(SIZE_FLAG) \
                $(if $(call on,$(RECURSIVE)),-r) $(if $(call on,$(NO_PRETTY)),--no-pretty)

# A `require-VAR` prerequisite stops with a helpful message when VAR is empty. Targets list
# it before the image, so a missing variable is reported before any Docker build.
require-%:
	$(if $(strip $($*)),,$(error $* is required, e.g. `make $(firstword $(MAKECMDGOALS)) $*=...`; see `make help`))

# ---------------------------------------------------------------------------
# Help
# ---------------------------------------------------------------------------

# The help text is printed by one shell, because starting a shell per line is slow when
# security software inspects every new process
define HELP_HEAD
exploderino: turn Office, OpenDocument, EPUB and XPS documents into directories of readable XML,
and back again

Usage: make <target> [VARIABLE=value ...]

Targets:
endef

define HELP_TAIL

Variables:
    RUNNER=docker|local  Run in the Docker image (default) or with uv from this checkout
    IMAGE=name           Docker image name (default: exploderino)
    MOUNT=dir            Docker: directory mounted at /work (default: this one; ~ and
                         relative paths work). With RUNNER=docker, paths must be relative to MOUNT.
    FILE=...             Document(s) for explode and verify
    DIR=...              Exploded directory(ies) for implode
    PATHS=...            Documents and/or exploded directories for auto
    ARGS=...             Raw arguments for run
    OUT=path             Output directory (explode) or file (implode); single input only
    FORCE=1              Overwrite existing output (-f)
    RECURSIVE=1          Also explode embedded documents (-r)
    NO_PRETTY=1          Keep XML parts byte-for-byte as stored (--no-pretty)
    MAX_SIZE=bytes       Limit on total inflated size (--max-size, default 2 GiB)
    JSON=1               Print machine-readable results (--json)
    SBOM_DIR=dir         Where the sbom targets write (default: sbom)
    SYFT_IMAGE=image     Syft image for sbom-image (default: anchore/syft:v1.55.0)

    FORCE, RECURSIVE, NO_PRETTY and JSON are on for any value except empty, 0, no, false, off.
    Quote several paths (FILE='a.docx b.xlsx'), and add inner quotes for spaces in a name
    (FILE='"my deck.pptx"').

Examples:
    make build                                     # build the Docker image
    make explode FILE=deck.pptx                    # -> deck.pptx.exploded/
    make explode FILE='a.docx b.xlsx' RECURSIVE=1  # several files, plus embedded docs
    make explode FILE=deck.pptx OUT=work/deck FORCE=1
    make implode DIR=deck.pptx.exploded OUT=deck-edited.pptx
    make implode DIR=deck.pptx.exploded FORCE=1    # overwrite deck.pptx
    make verify FILE=deck.pptx JSON=1              # check the round trip, as JSON
    make auto PATHS='new.docx old.odt.exploded'    # explode or implode each, by type
    make run ARGS='explode --help'                 # anything the CLI accepts
    make -n explode FILE=deck.pptx                 # print the command without running it
    make explode FILE=report.docx MOUNT=~/Documents          # a file in another directory
    make explode FILE=~/Documents/report.docx RUNNER=local   # no Docker, any path
    make sbom                                      # CycloneDX SBOM -> sbom/exploderino.cdx.json
    make sbom-image                                # SPDX + CycloneDX SBOM of the image
    make check                                     # lint, format check and tests

Typical edit loop:
    make explode FILE=deck.pptx
    $$EDITOR deck.pptx.exploded/ppt/slides/slide1.xml
    make implode DIR=deck.pptx.exploded OUT=deck-edited.pptx

Full documentation: docs/makefile.md
endef
export HELP_HEAD HELP_TAIL

.PHONY: help
help: ## Show this help (default)
	@printf '%s\n' "$$HELP_HEAD"; \
	awk 'BEGIN {FS = ":.*## "} \
		/^# ---- / {printf "\n  %s\n", substr($$0, 8)} \
		/^[a-zA-Z_-]+:.*## / {printf "    \033[36m%-14s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST); \
	printf '%s\n' "$$HELP_TAIL"

# ---- Run exploderino

.PHONY: explode implode verify auto run version
explode: require-FILE $(NEEDS_IMAGE) ## Explode documents: FILE=... [OUT= FORCE=1 RECURSIVE=1 NO_PRETTY=1 MAX_SIZE=]
	$(EXPLODERINO) $(GLOBAL_FLAGS) explode $(EXPLODE_FLAGS) $(FILE)

implode: require-DIR $(NEEDS_IMAGE) ## Implode exploded directories: DIR=... [OUT= FORCE=1]
	$(EXPLODERINO) $(GLOBAL_FLAGS) implode $(OUT_FLAG) $(FORCE_FLAG) $(DIR)

verify: require-FILE $(NEEDS_IMAGE) ## Check that documents round-trip unchanged: FILE=... [MAX_SIZE=]
	$(EXPLODERINO) $(GLOBAL_FLAGS) verify $(SIZE_FLAG) $(FILE)

auto: require-PATHS $(NEEDS_IMAGE) ## Explode files and implode exploded dirs: PATHS=... [same options as explode]
	$(EXPLODERINO) $(GLOBAL_FLAGS) auto $(EXPLODE_FLAGS) $(PATHS)

run: require-ARGS $(NEEDS_IMAGE) ## Run exploderino with raw arguments: ARGS='...'
	$(EXPLODERINO) $(ARGS)

version: $(NEEDS_IMAGE) ## Print the exploderino version
	$(EXPLODERINO) --version

# ---- Docker

.PHONY: build rebuild ensure-image shell docker-clean
DOCKER_BUILD = docker build --build-arg VERSION=$(VERSION) -t $(IMAGE)

build: ## Build the Docker image
	$(DOCKER_BUILD) .

rebuild: ## Rebuild the Docker image from scratch, pulling fresh base images
	$(DOCKER_BUILD) --pull --no-cache .

# Builds without $(MAKE), which make would run even under `make -n`
ensure-image:
	@docker image inspect $(IMAGE) >/dev/null 2>&1 || $(DOCKER_BUILD) .

shell: ensure-image ## Open a shell in the container, with MOUNT at /work
	docker run --rm -it -u "$$(id -u):$$(id -g)" -v "$(MOUNT):/work" --entrypoint bash $(IMAGE)

docker-clean: ## Remove the Docker image
	-docker image rm $(IMAGE)

# ---- Software bill of materials (SBOM)

.PHONY: sbom sbom-image sbom-show
sbom: ## Write the CycloneDX SBOM of exploderino and its dependencies, from uv.lock
	@mkdir -p "$(SBOM_DIR)"
	uv export --frozen --no-dev --extra ole --format cyclonedx1.5 --preview-features sbom-export \
		--output-file "$(SBOM_DIR)/exploderino.cdx.json" >/dev/null
	@echo "wrote $(SBOM_DIR)/exploderino.cdx.json"

sbom-image: ensure-image ## Scan the whole image (OS + Python) with Syft: SPDX and CycloneDX
	@mkdir -p "$(SBOM_DIR)"
	@rm -rf "$(SBOM_DIR)/.work" && mkdir -p "$(SBOM_DIR)/.work"
	# Syft runs as you, so it gets writable temp and cache folders inside the mount. It writes
	# there too, and the results replace the old SBOMs only if every step succeeds.
	docker save $(IMAGE) -o "$(SBOM_DIR)/.work/image.tar" \
	&& docker run --rm -u "$$(id -u):$$(id -g)" -v "$(abspath $(SBOM_DIR)):/sbom" \
		-e TMPDIR=/sbom/.work -e SYFT_CACHE_DIR=/sbom/.work/cache -e SYFT_CHECK_FOR_APP_UPDATE=false \
		$(SYFT_IMAGE) scan docker-archive:/sbom/.work/image.tar \
		--source-name $(IMAGE) --source-version $(VERSION) \
		-o spdx-json=/sbom/.work/exploderino-image.spdx.json \
		-o cyclonedx-json=/sbom/.work/exploderino-image.cdx.json \
	&& mv "$(SBOM_DIR)"/.work/exploderino-image.*.json "$(SBOM_DIR)"/; \
	status=$$?; rm -rf "$(SBOM_DIR)/.work"; exit $$status
	@echo "wrote $(SBOM_DIR)/exploderino-image.spdx.json and $(SBOM_DIR)/exploderino-image.cdx.json"

sbom-show: ensure-image ## Print the SBOM shipped inside the image
	@docker run --rm --entrypoint cat $(IMAGE) /usr/share/doc/exploderino/sbom.cdx.json

# ---- Development

.PHONY: sync test test-oldest lint format format-check check smoke clean
sync: ## Create or update .venv with the dev dependencies
	uv sync

test: ## Run the test suite
	uv run python -m pytest

# --isolated runs in a throwaway 3.9 environment, so .venv keeps its own Python
test-oldest: ## Run the test suite on the oldest supported Python (3.9)
	uv run --isolated --python 3.9 python -m pytest

lint: ## Lint with ruff
	uv run python -m ruff check .

format: ## Format the code with ruff
	uv run python -m ruff format .

format-check: ## Check formatting without changing files
	uv run python -m ruff format --check .

check: lint format-check test ## Lint, check formatting and test

SMOKE_DIR := $(CURDIR)/.smoke
# Docker sees SMOKE_DIR as /work, so it takes relative paths; local needs full ones
SMOKE_AT   = MOUNT="$(SMOKE_DIR)"
SMOKE      = $(if $(filter local,$(RUNNER)),$(SMOKE_DIR)/)
smoke: $(NEEDS_IMAGE) ## Round-trip a generated .docx through the current RUNNER
	rm -rf "$(SMOKE_DIR)" && mkdir -p "$(SMOKE_DIR)"
	uv run python -c "import docx; d = docx.Document(); d.add_paragraph('hello'); d.save('$(SMOKE_DIR)/smoke.docx')"
	$(MAKE) --no-print-directory explode $(SMOKE_AT) FILE="$(SMOKE)smoke.docx"
	$(MAKE) --no-print-directory implode $(SMOKE_AT) DIR="$(SMOKE)smoke.docx.exploded" OUT="$(SMOKE)rebuilt.docx"
	$(MAKE) --no-print-directory verify $(SMOKE_AT) FILE="$(SMOKE)rebuilt.docx"
	rm -rf "$(SMOKE_DIR)"
	@echo "smoke test passed ($(RUNNER))"

clean: ## Remove caches and build output (never touches *.exploded directories)
	find . -name __pycache__ -type d -not -path './.venv/*' -prune -exec rm -rf {} +
	rm -rf .pytest_cache .ruff_cache dist build "$(SMOKE_DIR)"
