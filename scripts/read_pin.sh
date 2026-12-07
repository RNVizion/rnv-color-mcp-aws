#!/usr/bin/env bash
# The one reader of app/PIN (Session 5's D3). image.yml, deploy.yml and
# scripts/image_tag.sh call it and read the file no other way, so a line one of
# them refuses is refused by all of them, and first by the image.
#
#   bash scripts/read_pin.sh [pin file]      (default: app/PIN)
#
# app/PIN is one line, "<short> <full>": rnv-color-mcp's commit, abbreviated and
# whole. Prints the two, separated by one space, and exits 0; or prints why the
# file is refused to stderr and exits 1. Refused: a missing or empty file, more
# than one line, a line without both fields or with more, a full commit that is
# not 40 lowercase hex characters, a short one that is not 7 to 39 of them, and
# a short one that is not the full one's start.
set -euo pipefail

pin=${1:-app/PIN}
refuse() { echo "$pin: $1" >&2; exit 1; }

[ -f "$pin" ] || refuse "no such file"
lines=()
while IFS= read -r line || [ -n "$line" ]; do
  line=${line//$'\r'/}
  [ -n "${line//[[:space:]]/}" ] && lines+=("$line")
done < "$pin"
[ "${#lines[@]}" -ge 1 ] || refuse "empty: it must hold one line, \"<short> <full>\""
[ "${#lines[@]}" -eq 1 ] || refuse "${#lines[@]} lines: it must hold one, \"<short> <full>\""

read -r -a fields <<<"${lines[0]}"
[ "${#fields[@]}" -eq 2 ] || refuse "${#fields[@]} field(s): the line must be \"<short> <full>\", both the short and the full commit"
short=${fields[0]} full=${fields[1]}

[[ "$full" =~ ^[0-9a-f]{40}$ ]] || refuse "the full commit \"$full\" is not 40 lowercase hex characters"
[[ "$short" =~ ^[0-9a-f]{7,39}$ ]] || refuse "the short commit \"$short\" is not 7 to 39 lowercase hex characters"
[ "${full:0:${#short}}" = "$short" ] || refuse "the short commit $short is not the start of the full one, $full"

echo "$short $full"
