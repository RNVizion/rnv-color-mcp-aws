#!/usr/bin/env bash
# The image's tag (D4): what it was built from, so one tag is one image for good.
#
#   bash scripts/image_tag.sh [repository root]
#
# Prints "<the pin's first 12>-<the Dockerfile's SHA-256, its first 12>": the
# full commit from app/PIN, read by scripts/read_pin.sh (the one reader of it,
# Session 5's D3, which image.yml and deploy.yml call too), and the SHA-256 of
# app/Dockerfile's bytes as committed. A new pin or a changed Dockerfile is a
# new tag; a README change is not.
set -euo pipefail

root=${1:-.}
pin=$(bash "$(dirname "$0")/read_pin.sh" "$root/app/PIN")
read -r _short full <<<"$pin"
dockerfile=$(sha256sum "$root/app/Dockerfile" | cut -c1-12)
echo "${full:0:12}-$dockerfile"
