#!/usr/bin/env bash
# Tests scripts/redact_plan.sh on made-up text alone: no AWS, and no real
# function URL, account number or bucket name. Then checks that no workflow
# holds a redaction of its own, and that each workflow that prints Terraform's
# output calls the script.
#
#   bash scripts/test_redact_plan.sh
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
workflows="$here/../.github/workflows"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
fails=0 runs=0

# Made up, each of the shape the real one has.
bucket=made-up-state-bucket-for-tests
state_id=notrealstateid00000000000000000a
other_id=notrealotherid00000000000000000b
account=123456789012
digest=sha256:ab123456789012cd00000000000000000000000000000000000000000000ffff

# redacts NAME INPUT EXPECTED [URL_ID]: the output must be EXPECTED exactly.
redacts() {
  runs=$((runs + 1))
  local out
  if out=$(printf '%s\n' "$2" | TF_STATE_BUCKET="$bucket" URL_ID="${4:-}" bash "$here/redact_plan.sh" 2>"$tmp/err") \
      && [ "$out" = "$3" ]; then
    echo "ok   $1"
  else
    echo "FAIL $1: got \"$out\", wanted \"$3\", stderr \"$(cat "$tmp/err")\""; fails=$((fails + 1))
  fi
}

# refuses NAME INPUT [ARG]: exit non-zero, nothing on stdout, a reason on stderr.
# The environment is given as the caller sets it.
refuses() {
  runs=$((runs + 1))
  local out rc
  out=$(printf '%s\n' "$2" | bash "$here/redact_plan.sh" ${3:+"$3"} 2>"$tmp/err"); rc=$?
  if [ "$rc" -eq 0 ]; then
    echo "FAIL $1: accepted, printed \"$out\""; fails=$((fails + 1))
  elif [ -n "$out" ]; then
    echo "FAIL $1: refused but printed \"$out\""; fails=$((fails + 1))
  elif [ ! -s "$tmp/err" ]; then
    echo "FAIL $1: refused without saying why"; fails=$((fails + 1))
  else
    echo "ok   $1"
  fi
}

# A URL the state does not hold, as a plan that replaces it prints it: taken out
# by its host's shape, whatever URL_ID says.
redacts "a function URL the state does not hold" \
  "      ~ function_url = \"https://$state_id.lambda-url.us-east-2.on.aws/\" -> \"https://$other_id.lambda-url.us-east-2.on.aws/\"" \
  "      ~ function_url = \"https://<url-id>.lambda-url.<region>.on.aws/\" -> \"https://<url-id>.lambda-url.<region>.on.aws/\"" \
  "$state_id"
redacts "a function URL with no URL_ID given" \
  "url = https://$other_id.lambda-url.eu-west-1.on.aws/mcp" \
  "url = https://<url-id>.lambda-url.<region>.on.aws/mcp"
redacts "a function URL in capitals" \
  "HTTPS://${other_id^^}.LAMBDA-URL.US-EAST-2.ON.AWS/" \
  "HTTPS://<url-id>.lambda-url.<region>.on.aws/"

redacts "the state's own id, standing alone" \
  "      url_id = \"$state_id\"" \
  "      url_id = \"<url-id>\"" \
  "$state_id"
redacts "the state's id inside a longer word is left" \
  "x${state_id}y" \
  "x${state_id}y" \
  "$state_id"

redacts "an ARN" \
  "      role = \"arn:aws:iam::$account:role/rnv-color-mcp-aws-function\"" \
  "      role = \"arn:aws:iam::<account>:role/rnv-color-mcp-aws-function\""
redacts "ECR's host" \
  "      image_uri = \"$account.dkr.ecr.us-east-2.amazonaws.com/rnv-color-mcp-aws@$digest\"" \
  "      image_uri = \"<account>.dkr.ecr.us-east-2.amazonaws.com/rnv-color-mcp-aws@$digest\""

redacts "the bucket's name" \
  "Initializing the backend... bucket = \"$bucket\"" \
  "Initializing the backend... bucket = \"<state-bucket>\""
redacts "the bucket's name in capitals" \
  "s3://${bucket^^}/stack.tfstate" \
  "s3://<state-bucket>/stack.tfstate"

# Near-misses, left as written.
redacts "a digest whose hex holds twelve digits" \
  "      image = \"$digest\"" \
  "      image = \"$digest\""
redacts "a host that is not a function URL's" \
  "https://$other_id.lambda.us-east-2.on.aws/ and https://example.on.aws/" \
  "https://$other_id.lambda.us-east-2.on.aws/ and https://example.on.aws/"
redacts "eleven and thirteen digits" \
  "12345678901 1234567890123" \
  "12345678901 1234567890123"

# Refusals: none of the text printed.
unset TF_STATE_BUCKET URL_ID
refuses "TF_STATE_BUCKET unset" "bucket = \"$bucket\" arn:aws:iam::$account:root"
TF_STATE_BUCKET="" refuses "TF_STATE_BUCKET empty" "bucket = \"$bucket\" arn:aws:iam::$account:root"
export TF_STATE_BUCKET="$bucket"
refuses "an argument, which perl would read as a file" "text" "$tmp/err"
unset TF_STATE_BUCKET

# No workflow holds a redaction of its own: no redact() function, and none of
# the script's placeholders written by a sed or perl of its own.
runs=$((runs + 1))
if [ ! -d "$workflows" ] || ! ls "$workflows"/*.yml >/dev/null 2>&1; then
  echo "FAIL no workflow holds a redaction of its own: no workflows at $workflows"; fails=$((fails + 1))
elif own=$(grep -nE '(^|[^A-Za-z0-9_])redact[A-Za-z0-9_]*[[:space:]]*\(\)|<(url-id|state-bucket|account|region)>' "$workflows"/*.yml); then
  echo "FAIL no workflow holds a redaction of its own:"; echo "$own" | sed 's/^/       /'; fails=$((fails + 1))
else
  echo "ok   no workflow holds a redaction of its own"
fi

# Each workflow that prints Terraform's output calls the script.
for wf in pr.yml drift.yml deploy.yml; do
  runs=$((runs + 1))
  if grep -q 'scripts/redact_plan\.sh' "$workflows/$wf" 2>/dev/null; then
    echo "ok   $wf calls scripts/redact_plan.sh"
  else
    echo "FAIL $wf does not call scripts/redact_plan.sh"; fails=$((fails + 1))
  fi
done

echo "$((runs - fails)) of $runs passed"
[ "$fails" -eq 0 ]
