UV ?= uv

.DEFAULT_GOAL := help
.PHONY: help setup lint test check-all

help: ## show this list
	@grep -hE '^[a-zA-Z0-9%-]+:.*## ' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | expand -t 18

setup: ## install the pinned Python environment
	$(UV) sync --locked --all-extras

lint: ## ruff check, ruff format check, mypy
	$(UV) run ruff check
	$(UV) run ruff format --check
	$(UV) run mypy

test: ## unit and simulation tests (no Docker, no lab, no key)
	$(UV) run pytest -q

check-p%: ## acceptance check of one phase, for example make check-p0
	@$(UV) run python -m arlp.checks p$*

check-all: ## the checks of all phases that exist, one after the other
	@$(UV) run python -m arlp.checks all
