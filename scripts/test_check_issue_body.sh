#!/usr/bin/env bash
# Tests scripts/check_issue_body.sh on made-up text alone: no AWS, and no real
# function URL, account number, ARN or bucket name. Then checks the workflows:
# none holds an issue-body check of its own, none writes a job output named
# *body but what the script passed, every AWS CLI call in them sends its
# error text to a file, and ECR's scan status and time are checked against
# their shapes before a summary or an issue body holds them.
#
#   bash scripts/test_check_issue_body.sh
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
workflows="$here/../.github/workflows"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
fails=0 runs=0

# Made up, each of the shape the real one has.
bucket=made-up-state-bucket-for-tests
url_id=notrealurlid0000000000000000000a
account=123456789012
digest=sha256:ab123456789012cd00000000000000000000000000000000000000000000ffff
# This run's own link, its id twelve digits long: GitHub's run ids may reach it.
export GITHUB_SERVER_URL=https://github.com GITHUB_REPOSITORY=made-up-owner/made-up-repo GITHUB_RUN_ID=210987654321
run_url="$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID"
other_run_url="$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/210987654322"

# passes NAME BODY: exit 0, and the body printed byte for byte as it came.
passes() {
  runs=$((runs + 1))
  printf '%s' "$2" > "$tmp/in"
  if TF_STATE_BUCKET="$bucket" bash "$here/check_issue_body.sh" < "$tmp/in" > "$tmp/out" 2>"$tmp/err" \
      && cmp -s "$tmp/in" "$tmp/out"; then
    echo "ok   $1"
  else
    echo "FAIL $1: got \"$(cat "$tmp/out")\", stderr \"$(cat "$tmp/err")\""; fails=$((fails + 1))
  fi
}

# refuses NAME BODY [ARG]: exit non-zero, nothing on standard output, and a
# reason on standard error that quotes none of the made-up values. The
# environment is given as the caller sets it.
refuses() {
  runs=$((runs + 1))
  local out rc
  out=$(printf '%s\n' "$2" | bash "$here/check_issue_body.sh" ${3:+"$3"} 2>"$tmp/err"); rc=$?
  if [ "$rc" -eq 0 ]; then
    echo "FAIL $1: passed, printed \"$out\""; fails=$((fails + 1))
  elif [ -n "$out" ]; then
    echo "FAIL $1: refused but printed \"$out\""; fails=$((fails + 1))
  elif [ ! -s "$tmp/err" ]; then
    echo "FAIL $1: refused without saying why"; fails=$((fails + 1))
  elif grep -qiF -e "$bucket" -e "$account" -e "$url_id" -e "arn:aws" "$tmp/err"; then
    echo "FAIL $1: its reason quotes the body: \"$(cat "$tmp/err")\""; fails=$((fails + 1))
  else
    echo "ok   $1"
  fi
}

export TF_STATE_BUCKET="$bucket"

# Each of the four, refused. Each made so that it trips its own rule alone, so
# a test here fails when that one rule is taken out.
refuses "a function URL" \
  "the stack's URL is https://$url_id.lambda-url.us-east-2.on.aws/mcp"
refuses "a function URL in capitals, in another region" \
  "HTTPS://${url_id^^}.LAMBDA-URL.EU-WEST-1.ON.AWS/"
refuses "an ARN" \
  "**Changed outside Terraform:** arn:aws:s3:::made-up-object/key"
refuses "an ARN of another partition" \
  "role arn:aws-us-gov:iam::role/made-up"
refuses "twelve digits standing alone" \
  "account $account, in a sentence"
refuses "twelve digits in ECR's host" \
  "$account.dkr.ecr.us-east-2.amazonaws.com/rnv-color-mcp-aws"
refuses "another run's link, its id twelve digits" \
  "[a run]($other_run_url)"
refuses "the state bucket's name" \
  "bucket = \"$bucket\""
refuses "the state bucket's name in capitals" \
  "s3://${bucket^^}/stack.tfstate"

# Let through, as written.
passes "this run's own link, its id twelve digits" \
  "Read the finding in [the run]($run_url)."
passes "a digest whose hex holds twelve digits" \
  "Planned against the digest the state says is deployed, \`$digest\`."
passes "eleven and thirteen digits" \
  "12345678901 1234567890123"
passes "a host that is not a function URL's" \
  "https://$url_id.lambda.us-east-2.on.aws/ and https://example.on.aws/"
passes "a body of several lines, its last with no newline" \
  "$(printf '**pin behind by 3**: \`abc1234\`.\n\n```\nabc1234 def5678\n```\nThe next run closes this issue.')"
passes "an empty body" ""

# Refusals of the call itself: none of the body printed.
unset TF_STATE_BUCKET
refuses "TF_STATE_BUCKET unset" "a clean body"
TF_STATE_BUCKET="" refuses "TF_STATE_BUCKET empty" "a clean body"
export TF_STATE_BUCKET="$bucket"
refuses "an argument" "a clean body" "$tmp/err"
unset TF_STATE_BUCKET

have_workflows() {
  [ -d "$workflows" ] && ls "$workflows"/*.yml >/dev/null 2>&1
}

# No workflow holds an issue-body check of its own: no leaks() or the like, and
# no ARN pattern of its own; scripts/check_issue_body.sh is the one check.
runs=$((runs + 1))
if ! have_workflows; then
  echo "FAIL no workflow holds a check of its own: no workflows at $workflows"; fails=$((fails + 1))
elif own=$(grep -nE '(^|[^A-Za-z0-9_])leaks?[A-Za-z0-9_]*[[:space:]]*\(\)|arn:aws' "$workflows"/*.yml); then
  echo "FAIL no workflow holds a check of its own:"; echo "$own" | sed 's/^/       /'; fails=$((fails + 1))
else
  echo "ok   no workflow holds a check of its own"
fi

# joined FILE: FILE's lines, those ending in a backslash joined to the next,
# comments left out, each as "<line number>\t<text>".
joined() {
  perl -ne '
    chomp;
    $start = $. if !defined $buf;
    if (s/\\\s*$//) { $buf .= "$_ "; next; }
    $t = $buf . $_; undef $buf;
    print "$start\t$t\n" unless $t =~ /^\s*#/;
    END { print "$start\t$buf\n" if defined $buf }' "$1"
}

# bodies FILE: no job output named *body is written but what
# scripts/check_issue_body.sh passed. Prints each offence and exits 1 if there
# is one, 2 if FILE writes no such output at all (a check that found nothing
# to check proves nothing):
#
#   - a line naming an output *body<< or *body=, or writing any multi-line
#     output (whose name a helper may be given, as "${d}_body"), is not the
#     one shape that prints "$checked" and nothing else;
#   - checked is set anywhere but from the script's own standard output.
bodies() {
  joined "$1" | perl -F'\t' -lane '
    my ($n, $t) = ($F[0], join("\t", @F[1 .. $#F]));
    if (($t =~ /body(?:<<|=)/ && $t =~ /GITHUB_OUTPUT|<</) || ($t =~ /echo\s+"[^"]*<<\$/ && $t =~ /GITHUB_OUTPUT/)) {
      $found++;
      push @bad, "line $n: a *body output not written from \"\$checked\" alone"
        unless $t =~ /^\s*\{ echo "[A-Za-z0-9_\${}]*body<<\$eof"; printf \x27%s\\n\x27 "\$checked"; echo "\$eof"; \} >> "\$GITHUB_OUTPUT"\s*$/;
    }
    while ($t =~ /(?<![A-Za-z0-9_])checked(\+?=)/g) {
      my $rest = substr($t, pos($t));
      push @bad, "line $n: checked is set, but not from scripts/check_issue_body.sh"
        unless $1 eq "=" && $rest =~ /^\$\((?:[^()]*\|\s*)?bash\s+\S*scripts\/check_issue_body\.sh\s*\)/;
    }
    END { print for @bad; exit 1 if @bad; exit 2 unless $found; exit 0 }'
}

# aws_raw FILE: every AWS CLI call sends its error text to a file. Prints each
# offence and exits 1 if there is one, 2 if FILE holds no AWS CLI call at all.
# A call is `aws <service> <operation>` at a command's place (not in an echo's
# text); its error text must go `2>` to a file, not to the log, to /dev/, or to
# its standard output (2>&1), where a $( ) would carry it on.
aws_raw() {
  joined "$1" | perl -F'\t' -lane '
    my ($n, $t) = ($F[0], join("\t", @F[1 .. $#F]));
    while ($t =~ /(?:^|[;&|(!]|\b(?:if|then|do|else|elif|while|until|time))\s*aws\s+([a-z0-9-]+)\s+([a-z0-9-]+)/g) {
      my $call = "aws $1 $2";
      (my $cmd = substr($t, pos($t))) =~ s/\s*(?:;|&&|\|\||\||\)).*//s;
      $found++;
      if ($cmd =~ /(?<![0-9&>])2>\s*(?:"([^"]+)"|(\S+))/) {
        my $f = defined $1 ? $1 : $2;
        push @bad, "line $n: $call: its error text is sent to $f, not a file" if $f =~ m{^(?:&|/dev/)};
      } else {
        push @bad, "line $n: $call: its error text is not sent to a file";
      }
    }
    END { print for @bad; exit 1 if @bad; exit 2 unless $found; exit 0 }'
}

# check NAME FN FILE WANT: FN FILE must exit WANT (0 or 1), and say why when 1.
check() {
  runs=$((runs + 1))
  local out rc
  out=$("$2" "$3" 2>&1); rc=$?
  if [ "$rc" -eq "$4" ] && { [ "$4" -eq 0 ] || [ -n "$out" ]; }; then
    echo "ok   $1"
  else
    echo "FAIL $1: exit $rc, wanted $4"; [ -z "$out" ] || echo "$out" | sed 's/^/       /'; fails=$((fails + 1))
  fi
}

# The checks themselves, on made-up workflow lines: each passes the right shape
# and finds each wrong one, so a pass on the real workflows means something.
fixture() { local name=$1; shift; printf '%s\n' "$@" > "$tmp/$name.yml"; }
good_check='            if checked=$(head -c 60000 "$RUNNER_TEMP/body.md" | bash aws/scripts/check_issue_body.sh); then'
good_write='              { echo "body<<$eof"; printf '"'"'%s\n'"'"' "$checked"; echo "$eof"; } >> "$GITHUB_OUTPUT"'
fixture body-good "$good_check" "$good_write" \
  '              { echo "${1}_body<<$eof"; printf '"'"'%s\n'"'"' "$checked"; echo "$eof"; } >> "$GITHUB_OUTPUT"' \
  '                if [ "$held" != true ] && checked=$(printf '"'"'%s\n'"'"' "$text" | bash aws/scripts/check_issue_body.sh); then' \
  '                body=$(printf '"'"'%s\n'"'"' "$text")'
fixture body-cat "$good_check" \
  '              { echo "body<<$eof"; cat "$RUNNER_TEMP/body.md"; echo "$eof"; } >> "$GITHUB_OUTPUT"'
fixture body-line '            echo "pin_body=$text" >> "$GITHUB_OUTPUT"'
fixture body-helper '            { echo "$1<<$eof"; head -c 60000 "$2"; echo; echo "$eof"; } >> "$GITHUB_OUTPUT"'
fixture body-unchecked '            checked=$(cat "$RUNNER_TEMP/body.md")' "$good_write"
check "body check: the checked shape passes" bodies "$tmp/body-good.yml" 0
check "body check: a body written from its file is found" bodies "$tmp/body-cat.yml" 1
check "body check: a body written on one line is found" bodies "$tmp/body-line.yml" 1
check "body check: a helper writing an output it is given the name of is found" bodies "$tmp/body-helper.yml" 1
check "body check: checked set but not by the script is found" bodies "$tmp/body-unchecked.yml" 1

fixture aws-good \
  '          uri=$(aws lambda get-function --function-name "$FUNCTION_NAME" 2>"$RUNNER_TEMP/lambda.err")' \
  '          aws ecr get-login-password 2>"$RUNNER_TEMP/pw.err" \' \
  '            | docker login --username AWS --password-stdin "$REGISTRY" > "$RUNNER_TEMP/login.txt" 2>&1' \
  '          echo "| Function URL | `aws lambda get-function-url-config` in CloudShell |"'
fixture aws-none '          uri=$(aws lambda get-function --function-name "$FUNCTION_NAME" --output text)'
fixture aws-piped '          aws ecr get-login-password | docker login --password-stdin "$REGISTRY" 2>"$RUNNER_TEMP/login.err"'
fixture aws-merged '          out=$(aws ecr describe-images --repository-name r 2>&1)'
fixture aws-null '          aws ecr describe-images --repository-name r 2>/dev/null'
fixture aws-joined '          aws ecr describe-images \' '            --repository-name r --output text'
check "AWS CLI check: error text sent to files passes" aws_raw "$tmp/aws-good.yml" 0
check "AWS CLI check: a call with no redirect is found" aws_raw "$tmp/aws-none.yml" 1
check "AWS CLI check: a redirect that is the next command's is found" aws_raw "$tmp/aws-piped.yml" 1
check "AWS CLI check: error text sent to standard output is found" aws_raw "$tmp/aws-merged.yml" 1
check "AWS CLI check: error text sent to /dev/null is found" aws_raw "$tmp/aws-null.yml" 1
check "AWS CLI check: a call over two lines is found" aws_raw "$tmp/aws-joined.yml" 1

# The shapes ECR's scan status and scan time must be of before the summary or
# an issue body holds them, as they are written in drift.yml's jq (its string
# escapes doubled).
status_shape='\\A[A-Z_]{1,30}\\z'
time_shape='\\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\\.[0-9]{1,9})?(Z|[+-][0-9]{2}:[0-9]{2})\\z'

# ecr_shaped FILE: every read of ECR's imageScanStatus.status or
# imageScanCompletedAt checks it against its shape, and puts "not of its
# shape" in its place where it is not. Prints each offence and exits 1 if there
# is one, 2 if FILE reads neither.
ecr_shaped() {
  joined "$1" | STATUS_SHAPE="$status_shape" TIME_SHAPE="$time_shape" perl -F'\t' -lane '
    my ($n, $t) = ($F[0], join("\t", @F[1 .. $#F]));
    # Each field: the word that marks a read of it, its path, the variable it
    # is read into, the default when ECR gives none, and its shape.
    for my $r (["imageScanStatus", "imageScanStatus.status", "status", "none", $ENV{STATUS_SHAPE}],
               ["imageScanCompletedAt", "imageScanFindings.imageScanCompletedAt", "when", "unknown", $ENV{TIME_SHAPE}]) {
      my ($field, $path, $var, $default, $shape) = @$r;
      # imageScanStatus.description goes to the log through the redactor alone.
      next unless $t =~ /\Q$field\E(?!\.description)/;
      $found++;
      push @bad, "line $n: $field is used without the check of its shape"
        unless $t =~ /^\s*\Q$var\E=\$\(jq -r \x27\.\Q$path\E \/\/ "\Q$default\E" \| if \. == "\Q$default\E" or \(type == "string" and test\("\Q$shape\E"\)\) then \. else "not of its shape" end\x27 "\$f"\)\s*$/;
    }
    END { print for @bad; exit 1 if @bad; exit 2 unless $found; exit 0 }'
}

fixture ecr-good \
  '          status=$(jq -r '"'"'.imageScanStatus.status // "none" | if . == "none" or (type == "string" and test("'"$status_shape"'")) then . else "not of its shape" end'"'"' "$f")' \
  '          when=$(jq -r '"'"'.imageScanFindings.imageScanCompletedAt // "unknown" | if . == "unknown" or (type == "string" and test("'"$time_shape"'")) then . else "not of its shape" end'"'"' "$f")'
fixture ecr-status-raw '          status=$(jq -r '"'"'.imageScanStatus.status // "none"'"'"' "$f")'
fixture ecr-time-raw '          when=$(jq -r '"'"'.imageScanFindings.imageScanCompletedAt // "unknown"'"'"' "$f")'
fixture ecr-status-loose \
  '          status=$(jq -r '"'"'.imageScanStatus.status // "none" | if . == "none" or (type == "string" and test("[A-Z_]+")) then . else "not of its shape" end'"'"' "$f")'
fixture ecr-time-again "$(sed -n 2p "$tmp/ecr-good.yml")" \
  '          echo "scanned at $(jq -r .imageScanFindings.imageScanCompletedAt "$f")" >> "$GITHUB_STEP_SUMMARY"'
check "ECR shape check: the checked status and time pass" ecr_shaped "$tmp/ecr-good.yml" 0
check "ECR shape check: a status used as ECR gave it is found" ecr_shaped "$tmp/ecr-status-raw.yml" 1
check "ECR shape check: a time used as ECR gave it is found" ecr_shaped "$tmp/ecr-time-raw.yml" 1
check "ECR shape check: a status checked against another shape is found" ecr_shaped "$tmp/ecr-status-loose.yml" 1
check "ECR shape check: a second, unchecked read of the time is found" ecr_shaped "$tmp/ecr-time-again.yml" 1

# The two shapes themselves, on made-up values: each lets its own form through
# and nothing else. Perl reads \A, \z and these classes as jq does.
# of_shape NAME SHAPE WANT VALUE: VALUE matches SHAPE (WANT 0) or does not (1).
of_shape() {
  runs=$((runs + 1))
  local rc
  SHAPE="${2//\\\\/\\}" perl -e 'exit(($ARGV[0] =~ /$ENV{SHAPE}/) ? 0 : 1)' -- "$4"; rc=$?
  if [ "$rc" -eq "$3" ]; then echo "ok   $1"; else echo "FAIL $1: exit $rc, wanted $3"; fails=$((fails + 1)); fi
}
of_shape "status shape: COMPLETE" "$status_shape" 0 COMPLETE
of_shape "status shape: SCAN_ELIGIBILITY_EXPIRED" "$status_shape" 0 SCAN_ELIGIBILITY_EXPIRED
of_shape "status shape: thirty capitals" "$status_shape" 0 "$(printf 'A%.0s' {1..30})"
of_shape "status shape: thirty-one capitals refused" "$status_shape" 1 "$(printf 'A%.0s' {1..31})"
of_shape "status shape: lower case refused" "$status_shape" 1 complete
of_shape "status shape: a backtick refused" "$status_shape" 1 'FAILED`'
of_shape "status shape: a second line refused" "$status_shape" 1 "$(printf 'FAILED\narn')"
of_shape "status shape: an account number refused" "$status_shape" 1 "$account"
of_shape "status shape: empty refused" "$status_shape" 1 ""
of_shape "time shape: with an offset and fractions" "$time_shape" 0 "2026-12-20T20:24:02.123000-05:00"
of_shape "time shape: in UTC, whole seconds" "$time_shape" 0 "2026-12-20T20:24:02Z"
of_shape "time shape: seconds since the epoch refused" "$time_shape" 1 1766280242
of_shape "time shape: no zone refused" "$time_shape" 1 "2026-12-20T20:24:02"
of_shape "time shape: text after it refused" "$time_shape" 1 "2026-12-20T20:24:02Z [a link](https://example.com)"
of_shape "time shape: a second line refused" "$time_shape" 1 "$(printf '2026-12-20T20:24:02Z\n%s' "$bucket")"

# The real workflows. drift.yml makes every issue body; each workflow that
# calls the AWS CLI sends its error text to a file.
check "drift.yml writes no *body output but what scripts/check_issue_body.sh passed" bodies "$workflows/drift.yml" 0
check "drift.yml checks ECR's scan status and time against their shapes before use" ecr_shaped "$workflows/drift.yml" 0
for wf in "$workflows"/*.yml; do
  name=$(basename "$wf")
  [ "$name" = drift.yml ] && continue
  runs=$((runs + 1))
  out=$(bodies "$wf" 2>&1); rc=$?
  if [ "$rc" -eq 0 ] || [ "$rc" -eq 2 ]; then
    echo "ok   $name writes no *body output but what scripts/check_issue_body.sh passed"
  else
    echo "FAIL $name writes a *body output the script did not pass:"; echo "$out" | sed 's/^/       /'; fails=$((fails + 1))
  fi
done
for wf in drift.yml deploy.yml pr.yml; do
  check "$wf sends every AWS CLI call's error text to a file" aws_raw "$workflows/$wf" 0
done
for wf in "$workflows"/*.yml; do
  name=$(basename "$wf")
  case "$name" in drift.yml|deploy.yml|pr.yml) continue ;; esac
  runs=$((runs + 1))
  out=$(aws_raw "$wf" 2>&1); rc=$?
  if [ "$rc" -eq 0 ] || [ "$rc" -eq 2 ]; then
    echo "ok   $name sends every AWS CLI call's error text to a file"
  else
    echo "FAIL $name sends an AWS CLI call's error text to the log:"; echo "$out" | sed 's/^/       /'; fails=$((fails + 1))
  fi
done

echo "$((runs - fails)) of $runs passed"
[ "$fails" -eq 0 ]
