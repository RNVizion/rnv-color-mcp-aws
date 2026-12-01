# rnv-color-mcp-aws

The second deployment of [rnv-color-mcp](https://github.com/RNVizion/rnv-color-mcp): the same server, built into a container image and run on AWS Lambda behind the AWS Lambda Web Adapter. The first deployment is the Hugging Face Space, which remains the public one. Nothing public names this deployment.

This repository holds no server code. It builds `rnv-color-mcp` at the commit in [`app/PIN`](app/PIN) and never changes it. If the server needs a change to run this way, that change belongs to `rnv-color-mcp`'s owner and is not made here.

## What is here

| Path | What it is |
|---|---|
| `app/Dockerfile` | The image: `python:3.13-slim`, the Lambda Web Adapter 1.1.0, `rnv-color-mcp` installed as root from the build context, and stateless JSON-response HTTP with palettes in `/tmp` |
| `app/PIN` | The `rnv-color-mcp` commit the image is built from |
| `scripts/probe.py` | Probes a running image from outside, using the standard library only. Prints one line per probe and ends with `probe: N passed, M failed` |
| `scripts/test_probe.py` | The probe's tests, run against a stand-in server, showing that each probe can fail |
| `.github/workflows/image.yml` | Runs on every pull request and every push to `main`: builds the image, runs it as Lambda would, tests the probe and probes the image |
| `bootstrap/` | The one configuration applied by hand: the state bucket, GitHub's OIDC provider, the plan, deploy and function roles, and the ECR repository. See *Bootstrap, once* |
| `.github/workflows/pr.yml` | Runs on every pull request: `terraform fmt`, `init` and `validate` with no AWS access (`terraform`), then `terraform plan` with the plan role over OIDC, no key stored anywhere (`plan`) |

## Build and probe it locally

With Docker Desktop running, from the `rnv-color-mcp` clone (the build context), checked out at the commit in `app/PIN`:

```
cd C:\RNV\Dev\software\ai-services\rnv-color-mcp
git rev-parse --short HEAD
docker build -t rnv-color-mcp-aws:probe -f ..\rnv-color-mcp-aws\app\Dockerfile .
docker run -d --name rnvprobe --read-only --tmpfs /tmp --user 993:990 -p 7860:7860 rnv-color-mcp-aws:probe
python ..\rnv-color-mcp-aws\scripts\probe.py http://localhost:7860
docker rm -f rnvprobe
```

The second line must print the commit in `app/PIN`. The container runs read-only, with `/tmp` as its only writable path, as a user that owns nothing in the image, as Lambda would run it. If that user cannot read what was installed as root, the probe fails.

The probe's own tests need nothing but Python:

```
python scripts/test_probe.py
```

## How this image differs from rnv-color-mcp's own Dockerfile

`rnv-color-mcp`'s Dockerfile was written for its Hugging Face Space. It creates a uid-1000 `user`, installs with `pip install --user` into that user's home, and keeps palettes at `/home/user/app/data/palettes.json`. This image installs as root into the system site-packages and is run as `--user 993:990`. Palettes go to `/tmp/palettes.json` and are not durable without `HF_TOKEN`. It also sets `FASTMCP_STATELESS_HTTP`, `FASTMCP_JSON_RESPONSE` and the adapter's readiness path.

## Bootstrap, once

`bootstrap/` makes, in us-east-2, everything CI needs to reach AWS with no stored key:

- **the state bucket**, `rnv-color-mcp-aws-state-` and a suffix AWS adds: versioned, encrypted, public access blocked, TLS required;
- **GitHub's OIDC provider**;
- **the plan role**, trusted by this repository's pull requests alone, which reads and writes nothing;
- **the deploy role**, trusted by this repository's `main` alone, which may do only what the stack does: the function `rnv-color-mcp-aws`, its URL and permissions, its log group, a push to the ECR repository, `iam:PassRole` on the function's role, and the stack's state with its lock. It cannot change IAM, nor anything bootstrap made;
- **the function's execution role**, `rnv-color-mcp-aws-fn`, which may write its own log group and nothing else;
- **the ECR repository** `rnv-color-mcp-aws`: immutable tags, scan on push, the last 10 images kept, and a policy that lets Lambda pull the function's image.

It is applied by hand because it makes the roles CI would need to apply it, and the bucket its own state lives in. It is applied in AWS CloudShell, which signs in as the console session, so no access key ever exists. **Bootstrap changes only by hand, in CloudShell**: no role CI can assume can change it.

### Put Terraform in CloudShell

In AWS CloudShell, region US East (Ohio):

```
uname -m
TF=1.17.2; mkdir -p ~/bin ~/tf-get && cd ~/tf-get
for f in terraform_${TF}_linux_amd64.zip terraform_${TF}_SHA256SUMS terraform_${TF}_SHA256SUMS.sig; do curl -fsSLO https://releases.hashicorp.com/terraform/${TF}/$f; done
curl -fsSL https://www.hashicorp.com/.well-known/pgp-key.txt -o hashicorp.asc
gpg --show-keys --with-fingerprint hashicorp.asc
gpg --import hashicorp.asc
gpg --verify terraform_${TF}_SHA256SUMS.sig terraform_${TF}_SHA256SUMS
grep " terraform_${TF}_linux_amd64.zip$" terraform_${TF}_SHA256SUMS | sha256sum -c -
unzip -o terraform_${TF}_linux_amd64.zip terraform -d ~/bin && cd ~
export PATH=~/bin:$PATH; terraform version
```

The first line must print `x86_64`. The fingerprint `gpg --show-keys` prints must read `C874 011F 0AB4 0511 0D02 1055 3436 5D94 72D7 468F`, `gpg --verify` must say *Good signature*, and `sha256sum` must say *OK*. If any does not, stop.

`gpg --import` and `gpg --verify` are on separate lines on purpose: CloudShell has no `gpg-agent`, so the import can exit with an error even when the key was imported. Judge the import by `gpg --verify`'s *Good signature*, not by the import's exit status.

### Apply it, then move its state

With `main` protected first: the deploy role trusts `main`.

```
export PATH=~/bin:$PATH
git clone -q --branch session-2-bootstrap https://github.com/RNVizion/rnv-color-mcp-aws && cd rnv-color-mcp-aws/bootstrap
git log -1 --format=%h
printf 'terraform {\n  backend "local" {}\n}\n' > backend_override.tf
export TF_DATA_DIR=/tmp/tf-bootstrap
terraform init -input=false
terraform plan -input=false -out=first.plan
```

`TF_DATA_DIR` must be exported before `init`: the AWS provider does not fit in CloudShell's 1 GB home, so Terraform's `.terraform` directory goes to `/tmp`. Every later `terraform` command must run in a shell where it is still exported. The commit `git log` prints must be the head of the branch you mean to apply. The plan must **add** the bucket and its settings, the OIDC provider, three roles and their policies, and the ECR repository and its settings, and **change and destroy nothing**. Then:

```
terraform apply first.plan
B=$(terraform output -raw state_bucket)
rm backend_override.tf first.plan
terraform init -input=false -migrate-state -force-copy -backend-config="bucket=$B"
rm -f terraform.tfstate terraform.tfstate.backup
terraform plan -input=false
aws iam list-users --query 'Users[].UserName'
terraform output
```

The override file (`*_override.tf`, never committed) makes the first apply keep its state locally, since the bucket does not exist yet; `-migrate-state` then moves it into the bucket. The second `plan` must end *No changes*, and `list-users` must print `[]`: the account has no user that could hold an access key.

### The repository variables

Copied from `terraform output` in CloudShell straight into GitHub's repository variables (Settings, Secrets and variables, Actions, Variables), never into a file: an ARN carries the account's number.

| Variable | From `terraform output` |
|---|---|
| `TF_STATE_BUCKET` | `state_bucket` |
| `AWS_PLAN_ROLE_ARN` | `plan_role_arn` |
| `AWS_DEPLOY_ROLE_ARN` | `deploy_role_arn` |

## Decisions

The decisions table comes in Session 4.
