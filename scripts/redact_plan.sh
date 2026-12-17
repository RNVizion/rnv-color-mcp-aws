#!/usr/bin/env bash
# The one redactor of Terraform's output (init, plan, apply) and of anything else
# a workflow prints that could name the deployment. pr.yml, deploy.yml and
# drift.yml send every such text through it, to the log and to the summary
# alike, and hold no redaction of their own, so a rule added here is added to all
# of them.
#
#   URL_ID=<id or empty> TF_STATE_BUCKET=<name> bash scripts/redact_plan.sh < in > out
#
# Reads the text on standard input and writes it redacted to standard output.
# TF_STATE_BUCKET and URL_ID come from the environment, never as arguments, so
# neither is ever on a command line. It replaces:
#
#   - every Lambda function URL's host, by its shape, whatever its id: a plan
#     that replaces the URL, or one changed by hand in the console, prints an id
#     the state does not hold, and GitHub's masks know only the state's;
#   - the id in URL_ID, standing alone (it may be empty: bootstrap has none);
#   - the state bucket's name, in any case;
#   - any twelve digits standing alone, the account's number among them (in an
#     ARN or ECR's host). Standing alone: a digest's hex may hold twelve digits
#     in a row, and is left as it is.
#
# Refused, with none of the text printed and exit 1: an empty or unset
# TF_STATE_BUCKET (the bucket's name would be left in, unsaid), and any
# argument (perl would read it as a file to print).
set -euo pipefail

[ "$#" -eq 0 ] || { echo "redact_plan.sh takes no arguments: the text on standard input, TF_STATE_BUCKET and URL_ID from the environment" >&2; exit 1; }
[ -n "${TF_STATE_BUCKET:-}" ] || { echo "redact_plan.sh: TF_STATE_BUCKET is empty, so the bucket's name could not be taken out; nothing printed" >&2; exit 1; }

URL_ID="${URL_ID:-}" exec perl -pe '
  s/[a-z0-9]+\.lambda-url\.[a-z0-9-]+\.on\.aws/<url-id>.lambda-url.<region>.on.aws/gi;
  s/(?<![0-9A-Za-z])\Q$ENV{URL_ID}\E(?![0-9A-Za-z])/<url-id>/g if length $ENV{URL_ID};
  s/\Q$ENV{TF_STATE_BUCKET}\E/<state-bucket>/gi;
  s/(?<![0-9A-Za-z])[0-9]{12}(?![0-9A-Za-z])/<account>/g;'
