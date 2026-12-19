#!/usr/bin/env bash
# CS-23 clean-checkout release verification. Run from any directory with the pinned toolchain.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPO_URL="${RELEASE_QA_REPO_URL:-$(git -C "$ROOT_DIR" remote get-url origin)}"
TARGET_SHA="${1:-$(git -C "$ROOT_DIR" rev-parse HEAD)}"
WORKDIR="$(mktemp -d "${TMPDIR:-/tmp}/counterspec-release-qa.XXXXXX")"
cleanup() { rm -rf "$WORKDIR"; }
trap cleanup EXIT

echo "CS-23 clean-checkout QA"
echo "repository: $REPO_URL"
echo "sha: $TARGET_SHA"
echo "uv: $(uv --version)"
echo "node: $(node --version)"
echo "npm: $(npm --version)"

git clone --quiet --no-hardlinks "$REPO_URL" "$WORKDIR/repo"
git -C "$WORKDIR/repo" checkout --quiet --detach "$TARGET_SHA"
cd "$WORKDIR/repo"
test -z "$(git status --porcelain)" || { echo "Clean-checkout guard failed: clone is not clean."; exit 1; }

echo "== install =="
uv sync --locked --all-packages
npm ci --no-audit --no-fund
if [[ "${SKIP_BROWSER_INSTALL:-0}" != "1" ]]; then
  npm exec -- playwright install --only-shell chromium
fi

echo "== contracts, backend, differential, schema, typecheck, build =="
make test
make schema-check
make typecheck
make build

echo "== browser smoke (sequential) =="
npx playwright test --workers=1

echo "== whitespace and secret audit =="
git diff --check HEAD
python - <<'PY'
from pathlib import Path
import re
import subprocess
import sys

tracked = subprocess.check_output(["git", "ls-files"], text=True).splitlines()
bad_names = [
    path for path in tracked
    if (Path(path).name.startswith(".env") and Path(path).name != ".env.example")
    or path.endswith((".pem", ".key", ".p12"))
    or Path(path).name in {"id_rsa", "id_ed25519"}
]
if bad_names:
    print("Suspicious tracked files:", ", ".join(sorted(bad_names)))
    sys.exit(1)

patterns = (
    re.compile(r"\bfw_[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"Authorization:\s*Bearer\s+[A-Za-z0-9._-]{20,}"),
)
hits = []
for path in tracked:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        continue
    if any(pattern.search(text) for pattern in patterns):
        hits.append(path)
if hits:
    print("Potential credential patterns in tracked files:", ", ".join(sorted(set(hits))))
    sys.exit(1)

dist = Path("apps/frontend/dist")
if dist.exists():
    for path in dist.rglob("*"):
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if "COUNTERSPEC_INFERENCE_API_KEY" in text or "Bearer " in text:
            print("Potential credential marker in built frontend bundle:", path)
            sys.exit(1)

print(f"Secret audit passed across {len(tracked)} tracked files and the built frontend bundle.")
PY

if [[ "${COUNTERSPEC_RELEASE_LIVE:-0}" == "1" ]]; then
  : "${COUNTERSPEC_INFERENCE_API_KEY:?Set COUNTERSPEC_INFERENCE_API_KEY or omit COUNTERSPEC_RELEASE_LIVE}"
  : "${COUNTERSPEC_INFERENCE_MODEL:?Set COUNTERSPEC_INFERENCE_MODEL or omit COUNTERSPEC_RELEASE_LIVE}"
  echo "== live checks =="
  COUNTERSPEC_LIVE_SMOKE=1 uv run --locked --package counterspec-backend pytest -q -s apps/backend/tests/extraction/test_live_provider.py
  COUNTERSPEC_WORKFLOW_LIVE=1 npx playwright test workflow.spec.ts
  uv run --locked --package counterspec-backend python scripts/release_qa_live.py
else
  echo "Live checks skipped. Load the runtime environment and set COUNTERSPEC_RELEASE_LIVE=1 to enable them."
fi
