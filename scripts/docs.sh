#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DOCS_PROJECT="$ROOT/tools/docs"
export UV_CACHE_DIR="${UV_CACHE_DIR:-/tmp/uv-cache}"

usage() { echo "Usage: $0 {lint|docstrings|build|check|serve}" >&2; }
mode="${1:-check}"
cd "$ROOT"
uv sync --project "$DOCS_PROJECT" --locked

lint() {
  local paths=()
  [[ ! -f README.md ]] || paths+=(README.md)
  [[ ! -d docs ]] || paths+=(docs)
  if ((${#paths[@]})); then
    uv run --project "$DOCS_PROJECT" pymarkdown scan --recurse --respect-gitignore "${paths[@]}"
  fi
}

docstrings() {
  local paths=()
  for root in src scripts; do
    if [[ -d "$root" ]] && find "$root" -name .venv -prune -o -name '*.py' -print -quit | grep -q .; then paths+=("$root"); fi
  done
  for root in apps api; do
    [[ ! -d "$root" ]] || while IFS= read -r -d '' source; do paths+=("$source"); done \
      < <(find "$root" -type d -name src -not -path '*/tests/*' -not -path '*/.venv/*' -print0)
  done
  if ((${#paths[@]})); then
    uv run --project "$DOCS_PROJECT" interrogate --fail-under 100 --verbose \
      --exclude '**/tests/**' --exclude '**/test_*.py' --exclude '**/generated/**' "${paths[@]}"
  fi
}

build() { uv run --project "$DOCS_PROJECT" zensical build --strict --config-file "$ROOT/mkdocs.yml"; }
serve() { uv run --project "$DOCS_PROJECT" zensical serve --config-file "$ROOT/mkdocs.yml"; }

case "$mode" in
  lint) lint ;;
  docstrings) docstrings ;;
  build) build ;;
  check) lint; docstrings; build ;;
  serve) serve ;;
  *) usage; exit 2 ;;
esac
