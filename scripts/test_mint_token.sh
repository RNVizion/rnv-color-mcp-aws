#!/usr/bin/env bash
# Tests for mint_token.sh (Session 6's D4), against keys made here and removed
# when it ends, whatever happens. Needs bash, openssl and python3 (its standard
# library alone, run isolated with -I, to read the token's JSON back).
#
#   bash scripts/test_mint_token.sh
#
# The expected values (the header, the subject, ten minutes) are written out by
# hand here, not read from mint_token.sh, so a change to what it writes shows up
# as a failing test. Each refusal is required by its own message, with nothing
# on stdout: a failure for another reason is not proof (house practices, 3.2).
set -uo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
mint="$here/mint_token.sh"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
umask 077

openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$work/key.pem" 2>/dev/null
openssl pkey -in "$work/key.pem" -pubout -out "$work/public.pem"
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$work/other.pem" 2>/dev/null
openssl pkey -in "$work/other.pem" -pubout -out "$work/other-public.pem"
openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out "$work/ec.pem" 2>/dev/null

ISS=https://rnvizion.dev
AUD=https://probe0000000000.lambda-url.us-east-2.on.aws/mcp

passed=0 failed=0
ok() { echo "PASS  $1"; passed=$((passed + 1)); }
bad() { echo "FAIL  $1: $2"; failed=$((failed + 1)); }

# b64url_decode SEGMENT: the bytes a base64url segment with no padding holds.
b64url_decode() {
  local s=${1//-/+}
  s=${s//_//}
  while (( ${#s} % 4 )); do s+="="; done
  printf '%s' "$s" | openssl base64 -d -A
}

# claim TOKEN PART KEY: one value of the header (0) or the payload (1), as JSON.
claim() {
  local seg
  seg=$(cut -d. -f$(( $2 + 1 )) <<<"$1")
  b64url_decode "$seg" | python3 -I -c 'import json,sys; print(json.dumps(json.load(sys.stdin)[sys.argv[1]]))' "$3"
}

# verifies TOKEN PUBLIC_PEM: the RS256 signature checks out against that key.
verifies() {
  local h p s
  IFS=. read -r h p s <<<"$1"
  b64url_decode "$s" > "$work/sig.bin"
  printf '%s.%s' "$h" "$p" | openssl dgst -sha256 -verify "$2" -signature "$work/sig.bin" >/dev/null 2>&1
}

# refused NAME MESSAGE COMMAND...: exit 2, the message on stderr, stdout empty.
refused() {
  local name=$1 message=$2; shift 2
  local out err rc
  out=$("$@" 2>"$work/err"); rc=$?
  err=$(<"$work/err")
  if [ "$rc" -ne 2 ]; then bad "$name" "exit $rc, expected 2 ($err)"
  elif [ -n "$out" ]; then bad "$name" "printed ${#out} characters on stdout"
  elif [[ $err != *"$message"* ]]; then bad "$name" "stderr is ${err@Q}, expected it to contain ${message@Q}"
  else ok "$name"
  fi
}

# ---- a token, read back ----------------------------------------------------
before=$(date +%s)
token=$(bash "$mint" "$ISS" "$AUD" read write 3<"$work/key.pem")
rc=$?
after=$(date +%s)
[ "$rc" -eq 0 ] && ok "exit 0 with a key on fd 3" || bad "exit 0 with a key on fd 3" "exit $rc"

[[ $token =~ ^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$ ]] \
  && ok "three base64url segments, no padding, one line" \
  || bad "three base64url segments, no padding, one line" "not that shape (${#token} characters)"

header=$(b64url_decode "$(cut -d. -f1 <<<"$token")")
[ "$header" = '{"alg":"RS256","typ":"JWT"}' ] && ok "header RS256, JWT" || bad "header RS256, JWT" "$header"

verifies "$token" "$work/public.pem" && ok "the signature verifies with the key's public half" \
  || bad "the signature verifies with the key's public half" "openssl dgst -verify failed"
verifies "$token" "$work/other-public.pem" && bad "another key's public half refuses it" "it verified" \
  || ok "another key's public half refuses it"

expect_claim() {
  local got
  got=$(claim "$token" 1 "$1")
  [ "$got" = "$2" ] && ok "claim $1 is $2" || bad "claim $1 is $2" "got $got"
}
expect_claim iss '"https://rnvizion.dev"'
expect_claim aud '"https://probe0000000000.lambda-url.us-east-2.on.aws/mcp"'
expect_claim sub '"rnv-color-mcp-aws-probe"'
expect_claim scope '"read write"'

iat=$(claim "$token" 1 iat)
exp=$(claim "$token" 1 exp)
if [[ $iat =~ ^[0-9]+$ ]] && (( iat >= before && iat <= after )); then ok "iat is the time it was minted"
else bad "iat is the time it was minted" "iat $iat, minted between $before and $after"; fi
[ "$((exp - iat))" -eq 600 ] 2>/dev/null && ok "exp is ten minutes after iat" \
  || bad "exp is ten minutes after iat" "exp $exp, iat $iat"

claims=$(b64url_decode "$(cut -d. -f2 <<<"$token")" \
  | python3 -I -c 'import json,sys; print(" ".join(sorted(json.load(sys.stdin))))')
[ "$claims" = "aud exp iat iss scope sub" ] && ok "no claim but those six" || bad "no claim but those six" "$claims"

read_only=$(bash "$mint" "$ISS" "$AUD" read 3<"$work/key.pem")
[ "$(claim "$read_only" 1 scope)" = '"read"' ] && ok "one scope alone" \
  || bad "one scope alone" "$(claim "$read_only" 1 scope)"

# Given as the workflows give it: a pipe from bash's own printf.
key_text=$(<"$work/key.pem")
piped=$(bash "$mint" "$ISS" "$AUD" read write 3< <(printf '%s\n' "$key_text"))
verifies "$piped" "$work/public.pem" && ok "the key as a pipe, as the workflows give it" \
  || bad "the key as a pipe, as the workflows give it" "did not verify"
# GitHub may hand a pasted secret back with CRLF line ends.
crlf=$(bash "$mint" "$ISS" "$AUD" read 3< <(sed 's/$/\r/' "$work/key.pem"))
verifies "$crlf" "$work/public.pem" && ok "a key with CRLF line ends" \
  || bad "a key with CRLF line ends" "did not verify"

# ---- nothing kept ------------------------------------------------------------
mkdir -p "$work/cwd" "$work/tmp"
(cd "$work/cwd" && TMPDIR="$work/tmp" bash "$mint" "$ISS" "$AUD" read 3<"$work/key.pem" >/dev/null)
if [ -z "$(ls -A "$work/cwd" "$work/tmp" 2>/dev/null | grep -v ':$' | grep -v '^$')" ]; then
  ok "writes no file, in its directory or TMPDIR"
else
  bad "writes no file, in its directory or TMPDIR" "$(ls -A "$work/cwd" "$work/tmp")"
fi

# ---- refusals ------------------------------------------------------------------
refused "no key on fd 3" "no signing key on file descriptor 3" \
  bash "$mint" "$ISS" "$AUD" read
refused "an empty fd 3" "file descriptor 3 is empty" \
  bash -c 'bash "$0" "$1" "$2" read 3</dev/null' "$mint" "$ISS" "$AUD"
refused "a public key on fd 3" "does not hold an RSA private key" \
  bash -c 'bash "$0" "$1" "$2" read 3<"$3"' "$mint" "$ISS" "$AUD" "$work/public.pem"
refused "an EC key on fd 3" "does not hold an RSA private key" \
  bash -c 'bash "$0" "$1" "$2" read 3<"$3"' "$mint" "$ISS" "$AUD" "$work/ec.pem"
refused "no scope" "usage: mint_token.sh" \
  bash -c 'bash "$0" "$1" "$2" 3<"$3"' "$mint" "$ISS" "$AUD" "$work/key.pem"
refused "an issuer over http" "the issuer is not an https address" \
  bash -c 'bash "$0" http://rnvizion.dev "$1" read 3<"$2"' "$mint" "$AUD" "$work/key.pem"
refused "an audience with a quote in it" "the audience is not an https address" \
  bash -c 'bash "$0" "$1" "https://a\"b/mcp" read 3<"$2"' "$mint" "$ISS" "$work/key.pem"
refused "a scope with a comma" "a scope is not lower-case letters alone" \
  bash -c 'bash "$0" "$1" "$2" read,write 3<"$3"' "$mint" "$ISS" "$AUD" "$work/key.pem"
refused "a scope with a quote" "a scope is not lower-case letters alone" \
  bash -c 'bash "$0" "$1" "$2" "read\"" 3<"$3"' "$mint" "$ISS" "$AUD" "$work/key.pem"

echo "test_mint_token: $passed passed, $failed failed"
[ "$failed" -eq 0 ]
