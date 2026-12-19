#!/usr/bin/env bash
set -euo pipefail

# Non-root compile test for Linuwu-Sense against the running kernel.
LINUWU_REPO="https://github.com/0x7375646F/Linuwu-Sense.git"
LINUWU_COMMIT="4483b6c38b9bb963ac9ada9ca476578e0c63cc08"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KVER="${1:-$(uname -r)}"

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "${WORK_DIR}"' EXIT

echo "Starting Linuwu-Sense compile test (kernel: ${KVER})..."
git clone --depth 1 "${LINUWU_REPO}" "${WORK_DIR}/linuwu-sense"
if ! git -C "${WORK_DIR}/linuwu-sense" cat-file -e "${LINUWU_COMMIT}^{commit}" 2>/dev/null; then
  git -C "${WORK_DIR}/linuwu-sense" fetch --depth 1 origin "${LINUWU_COMMIT}"
fi
git -C "${WORK_DIR}/linuwu-sense" checkout --quiet "${LINUWU_COMMIT}"

if [[ -d "${REPO_ROOT}/driver/patches" ]]; then
  shopt -s nullglob
  for patch in "${REPO_ROOT}/driver/patches/"*.patch; do
    echo "Applying patch: $(basename "${patch}")"
    git -C "${WORK_DIR}/linuwu-sense" apply "${patch}"
  done
  shopt -u nullglob
fi

make -C "${WORK_DIR}/linuwu-sense" KVER="${KVER}"
echo "SUCCESS: linuwu_sense.ko built cleanly (${KVER})."
