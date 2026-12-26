# Quick demo target used during Milestone 0; revised in later milestones.
.DEFAULT_GOAL := help

.PHONY: help preflight

help: ## Show available targets
	@grep -E '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-24s %s\n", $$1, $$2}'

preflight: ## Collect local tool and environment versions into docs/evidence/m0-preflight.json
	pwsh -NoProfile -File scripts/preflight/collect_env.ps1 -OutputPath docs/evidence/m0-preflight.json
