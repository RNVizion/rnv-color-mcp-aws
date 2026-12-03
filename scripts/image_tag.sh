#!/usr/bin/env bash
# The image's tag (D4): what it was built from, so one tag is one image for good.
#
#   bash scripts/image_tag.sh [repository root]
#
# Prints "<the pin's first 12>-<the Dockerfile's SHA-256, its first 12>": the
# full commit from app/PIN's second field (which image.yml and deploy.yml check
# the clone resolves to), and the SHA-256 of app/Dockerfile's bytes as committed.
# A new pin or a changed Dockerfile is a new tag; a README change is not.
set -euo pipefail

root=${1:-.}
read -r _short full < "$root/app/PIN" || true
[[ "${full:-}" =~ ^[0-9a-f]{40}$ ]] || { echo "app/PIN has no full 40-character commit" >&2; exit 1; }
dockerfile=$(sha256sum "$root/app/Dockerfile" | cut -c1-12)
echo "${full:0:12}-$dockerfile"
