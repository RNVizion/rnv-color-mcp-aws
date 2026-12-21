#!/usr/bin/env bash
# The one check of an issue body before it is published, or handed on to a job
# that publishes it. drift.yml sends each body through it where the body is
# made, before it becomes a job output, and again in the job that writes the
# issues, so a rule added here is added to both.
#
#   TF_STATE_BUCKET=<name> bash scripts/check_issue_body.sh < body > checked
#
# Reads the body on standard input. Where it is clean, prints it as it came and
# exits 0. Where it names any of these, prints none of it and exits 1:
#
#   - a Lambda function URL, by its host's shape, whatever its id or region;
#   - an ARN (arn:aws:, arn:aws-cn:, arn:aws-us-gov: and the like);
#   - twelve digits standing alone, the account's number among them. Standing
#     alone: a digest's hex may hold twelve digits in a row, and passes;
#   - the state bucket's name, in any case.
#
# This run's own link (from GITHUB_SERVER_URL, GITHUB_REPOSITORY and
# GITHUB_RUN_ID, as GitHub sets them) is taken out before the check, as its id
# may reach twelve digits; it is left in what is printed.
#
# Refused as well, with nothing printed and exit 1: an empty or unset
# TF_STATE_BUCKET (the body could not be checked for the bucket's name), and any
# argument (the body and the bucket come only from standard input and the
# environment, so neither is ever on a command line). The reason goes to
# standard error and never quotes the body.
set -euo pipefail

[ "$#" -eq 0 ] || { echo "check_issue_body.sh takes no arguments: the body on standard input, TF_STATE_BUCKET from the environment" >&2; exit 1; }
[ -n "${TF_STATE_BUCKET:-}" ] || { echo "check_issue_body.sh: TF_STATE_BUCKET is empty, so the body could not be checked for the state bucket's name; nothing printed" >&2; exit 1; }

run_url=""
if [ -n "${GITHUB_SERVER_URL:-}" ] && [ -n "${GITHUB_REPOSITORY:-}" ] && [ -n "${GITHUB_RUN_ID:-}" ]; then
  run_url="$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID"
fi

# The whole body is read before anything is printed, so a refusal prints none of it.
RUN_URL="$run_url" exec perl -0777 -ne '
  my $body = $_;
  my $t = $body;
  $t =~ s/\Q$ENV{RUN_URL}\E/<run>/g if length $ENV{RUN_URL};
  my @found;
  push @found, "a function URL" if $t =~ /[a-z0-9]+\.lambda-url\.[a-z0-9-]+\.on\.aws/i;
  push @found, "an ARN" if $t =~ /arn:aws[a-z-]*:/i;
  push @found, "twelve digits standing alone" if $t =~ /(?<![0-9A-Za-z])[0-9]{12}(?![0-9A-Za-z])/;
  push @found, "the state bucket\x27s name" if index(lc $t, lc $ENV{TF_STATE_BUCKET}) >= 0;
  if (@found) {
    print STDERR "check_issue_body.sh: the body names " . join(", ", @found) . "; nothing printed\n";
    exit 1;
  }
  print $body;'
