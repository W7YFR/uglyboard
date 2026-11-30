# uglyboard — plan hand-wired perfboard builds from a netlist.
#
# Everything under src/uglyboard is the product. tests/ holds its tests, and
# scripts/ holds the release tooling.

.DEFAULT_GOAL := help

# The release scripts use the standard library only. `uv run` gives them the
# Python this project declares, not whatever python3 is first on the PATH.
PY := uv run --quiet python

.PHONY: help
help: ## Show this help
	@grep -E '^[a-zA-Z_\\:-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN{FS="## "}{t=$$1; sub(/:[ \t].*$$/,"",t); gsub(/\\/,"",t); \
			printf "  \033[36m%-14s\033[0m %s\n", t, $$2}'

.venv: pyproject.toml uv.lock ## (internal) install the tool and its dev dependencies
	uv sync --locked
	@touch .venv

# ---- tests ---------------------------------------------------------------- #

.PHONY: test
test: .venv ## Run the tests
	uv run pytest

.PHONY: lint
lint: .venv ## Check the code with ruff, without changing it
	uv run ruff check
	uv run ruff format --check

.PHONY: format
format: .venv ## Fix what ruff can fix, and format the code
	uv run ruff check --fix
	uv run ruff format

# What CI's `test` job runs. Run it before asking for a commit.
.PHONY: check
check: lint test ## Lint and test, as CI does

# ---- releasing ------------------------------------------------------------ #

# The version moves on a branch, before the pull request, and CI only checks
# that it moved. Nothing in the pipeline can write to the repository — no token,
# no deploy key — which is only true because this step is a person's job.
#
# The bump comes from the branch you are standing on: feat/ is a minor, fix/
# and chore/ are patches.
.PHONY: bump\:dry
bump\:dry: ## Say what this branch would release, change nothing
	$(PY) scripts/version.py --dry-run --branch "$$(git rev-parse --abbrev-ref HEAD)"

.PHONY: bump
bump: ## Bump the version for this branch and commit it (run before the PR)
	$(PY) scripts/version.py --commit --branch "$$(git rev-parse --abbrev-ref HEAD)"

# Write the branch's entry under `## Unreleased` in CHANGELOG.md first. The
# bump moves it under the new version, and the lines this branch wrote become
# the PR body. A branch that releases nothing keeps its entry under
# Unreleased, and takes its title from the branch name, or TITLE.
.PHONY: pr
pr: ## Bump, push, and open or update this branch's PR (TITLE="..." for no-release)
	$(PY) scripts/pr.py $(if $(TITLE),--title "$(TITLE)")

.PHONY: tag
tag: ## Tag the current version at HEAD (on main, after merging)
	@v=$$($(PY) -c 'import sys; sys.path.insert(0, "scripts"); from version import PYPROJECT, read_version; print(read_version(PYPROJECT.read_text()))'); \
		git tag -a "v$$v" -m "v$$v" && echo "tagged v$$v — \`git push origin v$$v\` when you mean it"

# Pushes the one new tag, not every local tag the way `git push --tags` does.
# The tag message and the GitHub release notes are the version's CHANGELOG.md
# entry. `--cleanup=whitespace` keeps its `###` headings, which git strips as
# comments by default.
# A merge that changed no build input kept the version, so it gets no tag.
# Run from a branch, it stops unless that branch's pull request is merged.
# Run from main, it offers the branch that main's last merge names.
# Run from a worktree while another checkout has main, it does the main steps
# in that checkout. Git cannot delete a branch a worktree holds, so the branch
# is kept: remove the worktree and its branch in Orca.
# It offers the delete only when main contains the branch. `git branch -d`
# alone is not enough: it also deletes a branch that its upstream contains,
# and `make pr` sets an upstream.
.PHONY: release
release: ## After merging: update main, tag and push its version, delete the branch
	@set -e; \
	git diff --quiet HEAD || { echo "Uncommitted changes — commit or stash first"; exit 1; }; \
	branch=$$(git rev-parse --abbrev-ref HEAD); \
	if [ "$$branch" != main ]; then \
		state=$$(gh pr view "$$branch" --json state --jq .state 2>/dev/null) \
			|| { echo "No pull request found for $$branch — open one with 'make pr', or run this from main"; exit 1; }; \
		[ "$$state" = MERGED ] || { echo "The pull request for $$branch is $$state, not merged — merge it first"; exit 1; }; \
	fi; \
	main_dir=$$(git worktree list --porcelain | awk '/^worktree /{d=substr($$0,10)} $$0=="branch refs/heads/main"{print d}'); \
	if [ -n "$$main_dir" ] && [ "$$main_dir" != "$$(git rev-parse --show-toplevel)" ]; then \
		echo "main is checked out in $$main_dir; releasing from there"; \
		cd "$$main_dir"; \
		git diff --quiet HEAD || { echo "Uncommitted changes in $$main_dir — commit or stash first"; exit 1; }; \
	else \
		git switch main; \
	fi; \
	git pull --ff-only; \
	v=$$($(PY) -c 'import sys; sys.path.insert(0, "scripts"); from version import PYPROJECT, read_version; print(read_version(PYPROJECT.read_text()))'); \
	if [ "$$v" = 0.0.0 ]; then \
		echo "The version is 0.0.0: nothing is released yet, so there is no tag"; \
	elif git rev-parse -q --verify "refs/tags/v$$v" >/dev/null; then \
		echo "v$$v is already tagged; main has no new version to release"; \
	else \
		notes=$$($(PY) scripts/changelog.py "$$v" 2>/dev/null || true); \
		printf 'v%s\n\n%s\n' "$$v" "$$notes" | git tag -a "v$$v" --cleanup=whitespace -F -; \
		git push origin "v$$v"; \
		if [ -n "$$notes" ]; then \
			printf '%s\n' "$$notes" | gh release create "v$$v" --verify-tag --title "v$$v" --notes-file - \
				|| echo "tagged v$$v, but the GitHub release failed; retry with gh release create"; \
		fi; \
	fi; \
	if [ "$$branch" = main ]; then \
		branch=$$($(PY) -c 'import sys; sys.path.insert(0, "scripts"); from version import branch_from_merge; print(branch_from_merge(sys.argv[1]) or "")' "$$(git log -1 --format=%s)"); \
	fi; \
	if [ -n "$$branch" ] && [ "$$branch" != main ] && git show-ref -q --verify "refs/heads/$$branch"; then \
		held=$$(git worktree list --porcelain | awk -v b="branch refs/heads/$$branch" '/^worktree /{d=substr($$0,10)} $$0==b{print d}'); \
		if [ -n "$$held" ]; then \
			echo "$$branch is checked out in $$held; kept. Remove the worktree and its branch in Orca."; \
			exit 0; \
		fi; \
		if ! git merge-base --is-ancestor "$$branch" main; then \
			echo "$$branch is not merged into main; kept"; \
			exit 0; \
		fi; \
		printf "Delete local branch %s? [Y/n] " "$$branch"; \
		read -r answer; \
		case "$$answer" in \
			[nN]*) echo "kept $$branch" ;; \
			*) git branch -d "$$branch" ;; \
		esac; \
	fi

# ---- housekeeping --------------------------------------------------------- #

.PHONY: clean
clean: ## Remove build output, caches and the virtual environment
	rm -rf .venv dist build out .pytest_cache .ruff_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
