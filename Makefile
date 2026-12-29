# Copied from Agent-Border-Router Makefile, commit 1e014c5. Changed: names and targets.
UV ?= uv
# --frozen, or uv would write a new uv.lock before a check can say that the old one does not fit
RUN = $(UV) run --frozen

.DEFAULT_GOAL := help
.PHONY: help setup tools tools-tla tools-mcp tools-keycloak lint test check-all FORCE

help: ## show this list
	@grep -hE '^[a-zA-Z0-9%-]+:.*## ' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | expand -t 18

setup: ## install the pinned Python environment
	$(UV) sync --locked --all-extras

tools: ## TLA+ tools, Keycloak and the MCP server into vendor/, checksums checked
	scripts/fetch-tools.sh all

tools-tla: ## only the TLA+ tools
	scripts/fetch-tools.sh tla

tools-mcp: ## only the MCP server, and the conformance kit that asks it
	scripts/fetch-tools.sh mcp

tools-keycloak: ## only Keycloak
	scripts/fetch-tools.sh keycloak

lint: ## ruff check, ruff format check, mypy
	$(RUN) ruff check
	$(RUN) ruff format --check
	$(RUN) mypy

test: ## unit and simulation tests (no Docker, no lab, no key)
	$(RUN) pytest -q

check-p%: FORCE ## acceptance check of one phase, for example make check-p0
	@$(RUN) python -m arlp.checks p$*

check-all: ## the checks of all phases that exist, one after the other
	@$(RUN) python -m arlp.checks all
