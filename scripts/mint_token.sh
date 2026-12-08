#!/usr/bin/env bash
# Mint a token for rnv-color-mcp's own auth (Session 6's D4), by openssl alone:
# no Python package, nothing installed, nothing kept.
#
#   bash scripts/mint_token.sh ISSUER AUDIENCE SCOPE... 3< <(printf '%s\n' "$SIGNING_KEY")
#
# Prints one RS256 JWT on stdout and nothing else, the token FastMCP's own
# RSAKeyPair.create_token writes (rnv-color-mcp's tests/gen_test_key.py):
# header {"alg":"RS256","typ":"JWT"}; claims iss, aud, sub
# (rnv-color-mcp-aws-probe), scope (the scopes, space-separated), iat, and exp
# ten minutes after iat.
#
# The signing key is read from file descriptor 3, an RSA private key in PEM:
# never an argument (an argument is any process's to read), never a file this
# script writes. The caller gives it as a pipe, as above; printf is bash's own,
# so the key is in no process's arguments there either.
#
# The caller masks the token before it uses it, in the shell that will use it:
#   t=$(bash scripts/mint_token.sh ...); echo "::add-mask::$t"
# A mask written from inside this script would be captured by $(...) with the
# token, and reach the runner only if the caller printed it.
#
# Exit 0 with the token; 2 when the arguments or the key are refused, with the
# reason on stderr and nothing on stdout.
set -euo pipefail
umask 077

die() { echo "mint_token.sh: $*" >&2; exit 2; }

[ "$#" -ge 3 ] || die "usage: mint_token.sh ISSUER AUDIENCE SCOPE... 3<KEY"
issuer=$1
audience=$2
shift 2

# Each value is written into the claims as it is, so each is held to a shape
# that needs no JSON escaping: an https address, and scopes of lower-case
# letters. Neither value is printed back; the audience is the function URL.
url_re='^https://[A-Za-z0-9.-]+(:[0-9]+)?(/[A-Za-z0-9._~/-]*)?$'
[[ $issuer =~ $url_re ]] || die "the issuer is not an https address"
[[ $audience =~ $url_re ]] || die "the audience is not an https address"
for s in "$@"; do
  [[ $s =~ ^[a-z]+$ ]] || die "a scope is not lower-case letters alone: ${s@Q}"
done
scope="$*"

# The key, read once, by bash itself, into this process alone.
{ true <&3; } 2>/dev/null || die "no signing key on file descriptor 3"
key=""
IFS= read -r -d '' key <&3 || true
[ -n "$key" ] || die "file descriptor 3 is empty"
# An RSA private key, or refused: an EC key would sign a token that says RS256
# and is not, and a public key cannot sign at all. -check prints no part of it.
openssl rsa -check -noout -in <(printf '%s\n' "$key") >/dev/null 2>&1 \
  || die "file descriptor 3 does not hold an RSA private key"

b64url() { openssl base64 -A | tr '+/' '-_' | tr -d '='; }

iat=$(date +%s)
exp=$((iat + 600))
header='{"alg":"RS256","typ":"JWT"}'
payload=$(printf '{"iss":"%s","aud":"%s","sub":"rnv-color-mcp-aws-probe","scope":"%s","iat":%d,"exp":%d}' \
  "$issuer" "$audience" "$scope" "$iat" "$exp")

signing_input="$(printf '%s' "$header" | b64url).$(printf '%s' "$payload" | b64url)"
signature=$(printf '%s' "$signing_input" \
  | openssl dgst -sha256 -binary -sign <(printf '%s\n' "$key") \
  | b64url) || die "openssl could not sign"
key=""
[ -n "$signature" ] || die "openssl gave no signature"

printf '%s.%s\n' "$signing_input" "$signature"
