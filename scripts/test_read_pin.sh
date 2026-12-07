#!/usr/bin/env bash
# Tests scripts/read_pin.sh and scripts/image_tag.sh's use of it.
#
#   bash scripts/test_read_pin.sh
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
fails=0 runs=0

full=5589c62af18f531d456275064807e82a641ee784

# accepts NAME CONTENT EXPECTED_OUTPUT
accepts() {
  runs=$((runs + 1))
  printf '%b' "$2" > "$tmp/PIN"
  local out
  if out=$(bash "$here/read_pin.sh" "$tmp/PIN" 2>"$tmp/err") && [ "$out" = "$3" ]; then
    echo "ok   $1"
  else
    echo "FAIL $1: got \"$out\", stderr \"$(cat "$tmp/err")\""; fails=$((fails + 1))
  fi
}

# refuses NAME CONTENT REASON_FRAGMENT (CONTENT "-" for no file at all)
refuses() {
  runs=$((runs + 1))
  rm -f "$tmp/PIN"
  [ "$2" = "-" ] || printf '%b' "$2" > "$tmp/PIN"
  local out
  if out=$(bash "$here/read_pin.sh" "$tmp/PIN" 2>"$tmp/err"); then
    echo "FAIL $1: accepted, printed \"$out\""; fails=$((fails + 1))
  elif [ -n "$out" ]; then
    echo "FAIL $1: refused but printed \"$out\" to stdout"; fails=$((fails + 1))
  elif ! grep -qF -- "$3" "$tmp/err"; then
    echo "FAIL $1: refused without naming \"$3\": $(cat "$tmp/err")"; fails=$((fails + 1))
  else
    echo "ok   $1"
  fi
}

accepts "the pin as committed"         "5589c62 $full\n"            "5589c62 $full"
accepts "no final newline"             "5589c62 $full"              "5589c62 $full"
accepts "CRLF, as Windows may write"   "5589c62 $full\r\n"          "5589c62 $full"
accepts "tabs and extra spaces"        "  5589c62\t $full  \n"      "5589c62 $full"
accepts "a longer short commit"        "5589c62af18f $full\n"       "5589c62af18f $full"
accepts "blank lines around it"        "\n5589c62 $full\n\n"        "5589c62 $full"

refuses "no file"                      "-"                          "no such file"
refuses "an empty file"                ""                           "empty"
refuses "blank lines only"             "\n \n"                      "empty"
refuses "the short commit alone"       "5589c62\n"                  "1 field(s)"
refuses "the full commit alone"        "$full\n"                    "1 field(s)"
refuses "three fields"                 "5589c62 $full extra\n"      "3 field(s)"
refuses "two lines"                    "5589c62 $full\n5589c62 $full\n" "2 lines"
refuses "a full commit too short"      "5589c62 ${full:0:39}\n"     "is not 40 lowercase hex"
refuses "a full commit too long"       "5589c62 ${full}0\n"         "is not 40 lowercase hex"
refuses "a full commit in capitals"    "5589c62 ${full^^}\n"        "is not 40 lowercase hex"
refuses "a full commit not hex"        "5589c62 ${full:0:39}g\n"    "is not 40 lowercase hex"
refuses "a short commit of 6"          "5589c6 $full\n"             "is not 7 to 39"
refuses "a short commit of 40"         "$full $full\n"              "is not 7 to 39"
refuses "a short commit not its start" "d8c6362 $full\n"            "is not the start of the full one"
refuses "the two swapped"              "$full 5589c62\n"            "is not 40 lowercase hex"

# image_tag.sh reads the pin through read_pin.sh, and refuses what it refuses.
runs=$((runs + 1))
mkdir -p "$tmp/repo/app"
printf 'FROM scratch\n' > "$tmp/repo/app/Dockerfile"
printf '5589c62 %s\n' "$full" > "$tmp/repo/app/PIN"
want="${full:0:12}-$(sha256sum "$tmp/repo/app/Dockerfile" | cut -c1-12)"
if out=$(bash "$here/image_tag.sh" "$tmp/repo" 2>"$tmp/err") && [ "$out" = "$want" ]; then
  echo "ok   image_tag.sh: the tag from a good pin"
else
  echo "FAIL image_tag.sh: got \"$out\", wanted \"$want\": $(cat "$tmp/err")"; fails=$((fails + 1))
fi
runs=$((runs + 1))
printf 'd8c6362 %s\n' "$full" > "$tmp/repo/app/PIN"
if out=$(bash "$here/image_tag.sh" "$tmp/repo" 2>"$tmp/err"); then
  echo "FAIL image_tag.sh: accepted a short commit not the full one's start, printed \"$out\""; fails=$((fails + 1))
elif grep -qF "is not the start of the full one" "$tmp/err"; then
  echo "ok   image_tag.sh: refuses what read_pin.sh refuses, naming why"
else
  echo "FAIL image_tag.sh: refused without read_pin.sh's reason: $(cat "$tmp/err")"; fails=$((fails + 1))
fi

echo "$((runs - fails)) of $runs passed"
[ "$fails" -eq 0 ]
