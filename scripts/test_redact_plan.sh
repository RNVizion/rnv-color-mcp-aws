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

# tf_raw FILE: Terraform's output reaches no log but through the script. Prints
# each offence, and exits 1 if there is one, 2 if FILE holds no terraform init,
# plan or apply at all (a check that found nothing to check proves nothing):
#
#   - a terraform init, plan or apply (at a command's place, not in an echo's
#     text) whose standard output is not sent to a file, or whose standard error
#     is not sent after it (2>&1);
#   - a file that output was sent to, named anywhere else in FILE but as the
#     script's standard input (`redact_plan.sh < FILE`): a cat, head, tee or cp
#     of it prints, or carries, Terraform's raw output.
#
# Lines ending in a backslash are read joined to the next; comments are skipped.
# Left out: `init -backend=false`, which reads no state and holds no
# credentials (pr.yml's validate, whose output is printed as it is on purpose).
tf_raw() {
  perl -e '
    my ($file) = @ARGV;
    open my $fh, "<", $file or die "$file: $!\n";
    my (@lines, $buf, $start);
    $buf = "";
    while (my $l = <$fh>) {
      chomp $l;
      $start = $. if $buf eq "";
      if ($l =~ s/\\\s*$//) { $buf .= "$l "; next; }
      push @lines, [$start, $buf . $l]; $buf = "";
    }
    push @lines, [$start, $buf] if $buf ne "";
    my (@bad, %files, %strip, $found);
    for my $i (0 .. $#lines) {
      my ($n, $t) = @{$lines[$i]};
      next if $t =~ /^\s*#/;
      while ($t =~ /(?:^|[;&|(!]|\b(?:if|then|do|else|time))\s*terraform\s+(?:-\S+\s+)*(init|plan|apply)(?=\s|$)/g) {
        my $sub = $1;
        (my $cmd = substr($t, pos($t))) =~ s/\s*(?:;|&&|\|\||\||\bthen\b|\)).*//s;
        next if $sub eq "init" && $cmd =~ /(?:^|\s)-backend=false(?:\s|$)/;
        $found++;
        if ($cmd =~ /(?<![0-9&>])(>>?\s*(?:"([^"]+)"|([^\s"&]\S*)))/) {
          my ($redir, $f) = ($1, defined $2 ? $2 : $3);
          my $after = substr($cmd, $+[0]);
          if ($f =~ m{^/dev/}) {
            push @bad, "line $n: terraform $sub sent to $f, not a file";
          } elsif ($after !~ /(?:^|\s)2>&1(?:\s|$)/) {
            push @bad, "line $n: terraform $sub: its standard error is not sent to $f";
          } else {
            $files{$f} = 1; push @{$strip{$i}}, $redir;
          }
        } else {
          push @bad, "line $n: terraform $sub: its output is not sent to a file";
        }
      }
    }
    for my $i (0 .. $#lines) {
      my ($n, $t) = @{$lines[$i]};
      next if $t =~ /^\s*#/;
      for my $s (@{$strip{$i} || []}) { $t =~ s/\Q$s\E//; }
      for my $f (sort keys %files) {
        (my $u = $t) =~ s/redact_plan\.sh\s*<\s*"?\Q$f\E"?//g;
        push @bad, "line $n: $f, terraform output, named but not as scripts/redact_plan.sh'"'"'s input" if index($u, $f) >= 0;
      }
    }
    print "$_\n" for @bad;
    exit 1 if @bad;
    exit 2 unless $found;
    exit 0;
  ' "$1"
}

# tf_check NAME FILE WANT: tf_raw FILE must exit WANT (0 or 1), and say why when 1.
tf_check() {
  runs=$((runs + 1))
  local out rc
  out=$(tf_raw "$2" 2>&1); rc=$?
  if [ "$rc" -eq "$3" ] && { [ "$3" -eq 0 ] || [ -n "$out" ]; }; then
    echo "ok   $1"
  else
    echo "FAIL $1: exit $rc, wanted $3"; [ -z "$out" ] || echo "$out" | sed 's/^/       /'; fails=$((fails + 1))
  fi
}

# The check itself, on made-up workflow lines: it passes the right shape and
# finds each wrong one, so a pass on the real workflows means something.
fixture() { local name=$1; shift; printf '%s\n' "$@" > "$tmp/$name.yml"; }
good_plan='          terraform -chdir="$d" plan -no-color "${vars[@]}" > "$RUNNER_TEMP/p-$d.txt" 2>&1'
good_read='          URL_ID="$url_id" bash scripts/redact_plan.sh < "$RUNNER_TEMP/p-$d.txt" > "$RUNNER_TEMP/p-$d.redacted.txt"'
fixture good "$good_plan" "$good_read" '          cat "$RUNNER_TEMP/p-$d.redacted.txt"' \
  '            echo "\`terraform plan -detailed-exitcode\` of \`$1\` exited **2**"' \
  '          terraform -chdir="$d" init -backend=false -lockfile=readonly'
fixture raw "$good_plan" "$good_read" '          cat "$RUNNER_TEMP/p-$d.txt"'
fixture straight '          terraform -chdir="$d" init -lockfile=readonly -backend-config="bucket=$TF_STATE_BUCKET"'
fixture stderr '          terraform -chdir=stack apply -auto-approve > "$RUNNER_TEMP/a.txt"' \
  '          bash scripts/redact_plan.sh < "$RUNNER_TEMP/a.txt"'
fixture tee '          terraform -chdir=stack plan -no-color 2>&1 | tee "$RUNNER_TEMP/p.txt"'
fixture joined '          terraform -chdir=stack \' '            apply -auto-approve -no-color'
tf_check "check: the redacted shape passes" "$tmp/good.yml" 0
tf_check "check: a cat of the raw file is found" "$tmp/raw.yml" 1
tf_check "check: an init printing straight to the log is found" "$tmp/straight.yml" 1
tf_check "check: standard error left to the log is found" "$tmp/stderr.yml" 1
tf_check "check: a plan piped to tee is found" "$tmp/tee.yml" 1
tf_check "check: an apply over two lines is found" "$tmp/joined.yml" 1

# Each workflow that runs Terraform sends its init, plan and apply to a file,
# and prints that file only through the script.
for wf in pr.yml drift.yml deploy.yml; do
  tf_check "$wf prints no terraform init, plan or apply output but through scripts/redact_plan.sh" "$workflows/$wf" 0
done

echo "$((runs - fails)) of $runs passed"
[ "$fails" -eq 0 ]
