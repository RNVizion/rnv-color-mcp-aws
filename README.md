# rnv-color-mcp-aws

The second deployment of [rnv-color-mcp](https://github.com/RNVizion/rnv-color-mcp): the same server, built into a container image and run on AWS Lambda behind the AWS Lambda Web Adapter. The first deployment is the Hugging Face Space, which remains the public one. Nothing public names this deployment.

This repository holds no server code. It builds `rnv-color-mcp` at the commit in [`app/PIN`](app/PIN) and never changes it. If the server needs a change to run this way, that change belongs to `rnv-color-mcp`'s owner and is not made here.

## What is here

| Path | What it is |
|---|---|
| `app/Dockerfile` | The image: `python:3.13-slim` by its index digest, the Lambda Web Adapter 1.1.0, `rnv-color-mcp` installed as root from the build context, and stateless JSON-response HTTP with palettes in `/tmp` |
| `app/PIN` | The `rnv-color-mcp` commit the image is built from: one line, its first 7 characters, a space, then all 40 |
| `scripts/probe.py` | Probes a running image from outside, using the standard library only. Prints one line per probe and ends with `probe: N passed, M failed`. With `--compare-tools A B` it compares two servers' `tools/list` instead |
| `scripts/test_probe.py` | The probe's tests, run against a stand-in server, showing that each probe can fail |
| `.github/workflows/image.yml` | Runs on every pull request and every push to `main`: builds the image, runs it as Lambda would, tests the probe and probes the image. Where a pull request moves `app/PIN`, its summary also lists the tools the bump adds, removes and changes (information, not a gate) |
| `bootstrap/` | The one configuration applied by hand: the state bucket, GitHub's OIDC provider, the plan, deploy and function roles, and the ECR repository. See *Bootstrap, once* |
| `.github/workflows/pr.yml` | Runs on every pull request: `terraform fmt`, `init`, `validate` and `tflint` with no AWS access (`terraform`); `trivy config` in a job with no AWS and no token (`trivy`); then `terraform plan` of `bootstrap` and `stack` with the plan role over OIDC, no key stored anywhere (`plan`). `plan` runs only for a pull request from a branch of this repository that its owner opened and pushed; any other fails at its first step and says why |
| `stack/` | The service: the Lambda function, its function URL, the URL's two permissions and its log group. See *The service* |
| `.github/workflows/deploy.yml` | Runs on every push to `main`: builds and probes the image, pushes it, applies `stack/` with the deploy role, probes the live URL and plans again |
| `scripts/image_tag.sh` | Prints the image's tag: what it was built from |
| `scripts/read_pin.sh` | The one reader of `app/PIN`: prints its short and full commit, or refuses the line and says why. `image.yml`, `deploy.yml` and `image_tag.sh` read the pin through it alone, so a line one of them refuses, all of them refuse |
| `scripts/test_read_pin.sh` | The reader's tests, run by `image.yml` before it reads the pin |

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

### The repository secrets

Copied from `terraform output` in CloudShell straight into GitHub's repository secrets (Settings, Secrets and variables, Actions, Secrets), never into a file: an ARN carries the account's number. They are secrets, not variables, so GitHub masks them wherever they would reach a log, and no one can read them back from the settings page. The workflows also mask the account's number cut from each ARN, and the registry's host made from it. A repository variable of the same name is not read; delete it once the secret is set.

| Secret | From `terraform output` |
|---|---|
| `TF_STATE_BUCKET` | `state_bucket` |
| `AWS_PLAN_ROLE_ARN` | `plan_role_arn` |
| `AWS_DEPLOY_ROLE_ARN` | `deploy_role_arn` |

## The service

`stack/` makes, in us-east-2:

- **the function** `rnv-color-mcp-aws`: the image from ECR **by digest**, `x86_64`, 1024 MB, a 30-second timeout, run as the role `rnv-color-mcp-aws-fn` (made by bootstrap, read here by name), with the same environment the image sets (stateless JSON-response HTTP, palettes in `/tmp`, port 7860, the adapter's readiness path). No reserved concurrency: the account's limit of 10 leaves none to reserve;
- **its function URL**, auth `NONE`, buffered;
- **the two permissions** a new function URL needs, or callers get 403: anyone may call the URL while its auth type is `NONE`, and anyone may invoke the function **only through the URL**;
- **its log group** `/aws/lambda/rnv-color-mcp-aws`, kept 14 days, made before the function so Lambda never makes it.

Its state is `stack/terraform.tfstate` in the state bucket, locked while it changes. It takes one variable, `image`: the digest the function runs. The workflows give it, and it is never written in a file.

### How a merge deploys it

A merge to `main` runs `deploy.yml`. It runs one deploy at a time and never cancels one that is in progress. The run:

1. clones `rnv-color-mcp` at the commit in `app/PIN`, builds the image, runs it read-only as Lambda would, and probes it. If any probe fails, nothing reaches AWS;
2. names the image by what it was built from, `<the pin's first 12>-<the Dockerfile's SHA-256, its first 12>` (`scripts/image_tag.sh`). If ECR already holds that tag, the image is not pushed again: tags are immutable, so that tag is already this pin and this Dockerfile. Otherwise it pushes the tag. Either way it deploys **the digest ECR reports for the tag**;
3. pulls that digest from ECR, runs it read-only as Lambda would, and probes it. The tag binds the pin and the Dockerfile, not the bytes they build, so the digest is probed itself whether or not this run pushed it. If any probe fails, nothing is applied;
4. applies `stack/` with the deploy role;
5. runs `scripts/probe.py` against the function URL. It waits past a 403 while a new URL's permissions take effect;
6. compares the `tools/list` of the digest running locally with the URL's: names, descriptions and input schemas. Any difference fails the run;
7. plans `stack/` again, which must show no changes.

On a pull request, `pr.yml` plans `stack/` against the image the merge would deploy. If ECR holds this commit's tag, it plans against that image. If not (a new pin or a new Dockerfile), it plans against the image deployed now. Before the first deploy, it plans against the tag the merge will push. The plan's summary says which of the three it used. The plan role reads the state, and the plan runs the pull request's own Terraform, so `plan` runs only for the owner's own pull request from a branch here (above).

### How to read the deploy run

Open the newest run of `deploy.yml` on `main`. Its summary is a table:

| Row | What it should say |
|---|---|
| Image tag | the tag above |
| Probe, the image built here, before AWS | `probe: 8 passed, 0 failed` |
| Digest deployed | `sha256:...`, and whether this run pushed it |
| Probe, the digest to deploy, before the apply | `probe: 8 passed, 0 failed` |
| Apply | `applied` |
| Function URL | *not written here*, and where to read it |
| Probe, function URL | `probe: 8 passed, 0 failed` |
| First answer, function URL | `first answer after N.NNs`: the cold start, the first request after a deploy |
| tools/list, URL and image | `the same (N tools)` |
| Second plan | `No changes. Your infrastructure matches the configuration.` |

Under the table are the apply's and the second plan's output, with the account's number, the state bucket's name and the URL's id replaced by `<account>`, `<state-bucket>` and `<url-id>`. The digest and the tag carry none of them.

**The function URL is not written in this repository, nor in any run's log or summary.** The stack's output is sensitive, so Terraform prints `(sensitive value)`; the workflows read it from the state and mask it before anything can print it, so the log shows `***` where it would be. Read it in CloudShell:

```bash
aws lambda get-function-url-config --function-name rnv-color-mcp-aws --region us-east-2 --query FunctionUrl --output text
```

The deployment's own record holds it.

## Decisions

The build plan's decisions as built, and the session that built each. Where what was built differs from what the plan first said, the row says so.

| # | Decision | As built | Session |
|---|---|---|---|
| 1 | Where the Terraform lives | This repository, apart from `rnv-color-mcp`: a push to that repository's `main` deploys its Space, so Terraform there would make every infrastructure change a Space deploy | 0 |
| 3 | The tool | Terraform 1.17.2, fetched from HashiCorp and checked against its signed sums; the AWS provider's versions locked in `.terraform.lock.hcl` | 2 |
| 4 | Compute | Lambda, from a container image, with the Lambda Web Adapter (1.1.0, by digest), behind a function URL | 1, 3 |
| 5 | The server's code | Unchanged: `python server.py`, with `FASTMCP_STATELESS_HTTP` and `FASTMCP_JSON_RESPONSE` set in the environment | 1 |
| 6 | Palettes | In `/tmp`, with no Hugging Face token: every save answers `durable: false` | 1 |
| 7 | Auth | Off, as on the Space. Turning it on is Session 5, optional | 3 |
| 8 | Terraform state | One S3 bucket for `bootstrap/` and `stack/`, versioned, private, TLS only, locked with `use_lockfile`. Encrypted with S3's own keys (SSE-S3), not a KMS key: see *trivy's one exception* below | 2 |
| 9 | CI's access to AWS | GitHub OIDC, no stored key. The plan role is trusted by this repository's pull requests (and plans only the owner's own, from a branch here); the deploy role by `main` alone, protected before the role existed | 2, 3 |
| 10 | Third-party actions | None in any workflow, which is stricter than the plan's *pinned to a full commit SHA*. `trivy` runs in a job with no `id-token` and no AWS | 2, 4 |
| 11 | Region | `us-east-2`, not the plan's first `us-east-1` | 2 |
| 12 | The account | A new account on AWS's free plan | 0 |
| 13 | The image | Built in CI at the commit in `app/PIN`, tagged by the pin and the Dockerfile, pushed to ECR with immutable tags, deployed by digest; the last 10 images kept | 1, 3 |
| 14 | The account's details | Repository **secrets**, not variables as the plan first said, and masked in every log | 3 |
| 15 | What the probe asserts | What the server is, not how many tools it has: the URL's `tools/list` against the same digest run locally; `convert_color("brand gold")` answers `#d2bc93`; `save_palette` answers `durable: false`; requests with no session; three paths' statuses | 1, 3 |
| 16 | How the pin moves | By a pull request alone (*How to move the pin*). (b) Every pull request builds the image at the pin and probes it as Lambda would run it; (d) a pull request that moves the pin also prints the tools it adds, removes and changes, which is information and not a gate | 3, 4 |
| 17 | The function's environment | As the image sets it: the two FastMCP settings, palettes in `/tmp`, port 7860, the adapter's readiness path `/.well-known/glama.json`, buffered invoke mode | 1, 3 |

Session 4 added these to the gates:

| What | Where |
|---|---|
| `tflint` with its AWS ruleset, after `validate`, in `bootstrap/` and `stack/` | `pr.yml`, the `terraform` job |
| `trivy config`, failing on a high or critical misconfiguration, with the checks built into the pinned binary | `pr.yml`, the `trivy` job |
| Each tool and the ruleset at a pinned version, checked against a SHA-256 written in `pr.yml` and against its publisher's checksums file | `pr.yml` |
| The live probe told the anchor it expects, on a line of its own; every other probe uses `probe.py`'s default | `deploy.yml`, *Probe the function URL* |
| The function URL written nowhere in this repository: this README says where to read it | here |

**trivy's one exception.** `trivy` reports the state bucket's encryption as AWS-0132 (HIGH): it is encrypted with S3's own keys, not a customer managed KMS key. The bucket holds Terraform state alone, is private, versioned and TLS only, and only the plan and deploy roles reach it. A KMS key would add a key policy, grants to both roles and a monthly charge, and keep out no one who is not kept out now. So it is accepted where it stands: `#trivy:ignore:AWS-0132` above the encryption resource in `bootstrap/state.tf`, with this reason beside it. No other finding is ignored.

## How to move the pin

The pin moves only by a pull request, and a merge deploys it. Move it after a Dependabot security pull request merges on `rnv-color-mcp`: until then, the image here still carries the old lock. ECR's scan on push warns of a known vulnerability in the deployed image, but it gates nothing.

1. On a branch of this repository, write the new commit in `app/PIN` as the line already there is written: its first 7 characters, a space, then all 40. Check it with `bash scripts/read_pin.sh`, which prints the two or says why it refuses the line. It is the only reader of the pin, so a line it accepts here is accepted by `image`, `pr / plan` and the deploy run alike, and a line it refuses fails `image` first.
2. Open the pull request. **Its body names `rnv-color-mcp`'s phases between the old pin and the new one**, from the Build Runbook's phase list. The service's answers can change at a bump with no version number to show it.
3. Read its checks:
   - `image`: the image built at the new pin, run as Lambda would run it, and probed. **This is the gate.** Its summary, under *app/PIN*, lists the tools the bump adds, removes and changes. That list is information only, and it never fails the job.
   - `pr`'s `plan`: `bootstrap` must say *No changes*. `stack` is planned against the image deployed now, because the new tag is not in ECR yet, and the summary says so.
4. Merge it. The deploy run builds the image at the new pin, probes it, pushes it, probes the digest, applies, probes the URL, compares the URL's `tools/list` with the digest's, and plans again. Read it as in *How to read the deploy run*.

## How to tear it all down

The stack first, then bootstrap, in AWS CloudShell, region US East (Ohio), with Terraform installed as in *Put Terraform in CloudShell*. The deploy role cannot do this, and no workflow does.

The stack:

```
export PATH=~/bin:$PATH TF_DATA_DIR=/tmp/tf-stack
B=<the state bucket, from the repository secret TF_STATE_BUCKET>
git clone -q https://github.com/RNVizion/rnv-color-mcp-aws && cd rnv-color-mcp-aws/stack
terraform init -input=false -backend-config="bucket=$B"
terraform destroy -input=false -var "image=$(terraform output -raw image_digest)"
```

The plan must **destroy** the function, its URL, its two permissions and its log group, and nothing else. The function URL stops answering.

Then bootstrap. Its state lives in the bucket it destroys, so the state is moved out of the bucket first, then the bucket and the ECR repository are emptied, since neither is destroyed while it holds anything:

```
export TF_DATA_DIR=/tmp/tf-bootstrap
cd ../bootstrap
terraform init -input=false -backend-config="bucket=$B"
printf 'terraform {\n  backend "local" {}\n}\n' > backend_override.tf
terraform init -input=false -migrate-state -force-copy
aws ecr list-images --repository-name rnv-color-mcp-aws --region us-east-2 --query 'imageIds[*]' --output json > images.json
aws ecr batch-delete-image --repository-name rnv-color-mcp-aws --region us-east-2 --image-ids file://images.json
aws s3api list-object-versions --bucket "$B" --output json \
  --query '{Objects: [Versions, DeleteMarkers][][].{Key: Key, VersionId: VersionId}}' > versions.json
aws s3api delete-objects --bucket "$B" --delete file://versions.json
terraform destroy -input=false
```

The plan must **destroy** everything *Bootstrap, once* lists, and nothing else. If ECR holds no image, skip its two lines. Afterwards, delete the three repository secrets. The budget, the root user's MFA and the account stay, because they were never Terraform's.

Do this at the first of AWS's emails before the free plan ends, unless the account is upgraded instead.

## What the pipeline cannot see

The probe after the apply proves that the deployed function serves the image the pipeline built. It does not prove that the pin is the one you meant: that is the bump pull request's plan output, and the ECR digest. Nothing here tests the color engine itself: that is the job of `rnv-color-mcp`'s own test suite.

## The sabotage runs

Four pull requests, each one edit made on GitHub's site, each required to fail at the gate named for it. They show that each gate can fail. The first three are closed unmerged. The fourth is merged so that the live probe is seen failing, then reverted by its own pull request.

Line numbers are as of the merge that brought this list.

### 1. A formatting error: fails at `fmt` (#5)

- **Branch:** `sabotage-fmt`
- **Edit:** `stack/main.tf`, line 82, `  timeout     = 30` becomes `  timeout = 30` (the spaces that align it with `memory_size` removed).
- **Fails:** `pr / terraform`, at its step **fmt**. The run prints `stack/main.tf` and the diff that would restore the spaces, then exits with code 3. `validate` and `tflint` do not run after it.
- **Passes:** `pr / trivy`, `pr / plan` (both *No changes*) and `image`.

### 2. A bucket opened to the public: fails at `trivy` (#6)

- **Branch:** `sabotage-public-bucket`
- **Edit:** `bootstrap/state.tf`, line 36, `  block_public_acls       = true` becomes `  block_public_acls       = false`.
- **Fails:** `pr / trivy`, at its step **trivy config (high and critical fail)**. Its report counts a misconfiguration in `bootstrap/state.tf` and names `AWS-0086 (HIGH)`, the public access block not blocking public ACLs.
- **Passes:** `pr / terraform` (formatting, `validate` and `tflint` do not judge exposure) and `image`. `pr / plan` passes too, and its `bootstrap` plan shows the block **changed in place**: nothing is applied, because bootstrap changes only by hand.

### 3. A pin that cannot run: fails at the probe, before AWS (#9)

- **Branch:** `sabotage-pin`
- **Edit:** `app/PIN`, line 1, the pin becomes `d8c6362`, an older commit of `rnv-color-mcp`, written as the line already there is written.
- **The commit: `d8c6362`**, *Delete brand.py*, named by Chris. It deleted `engine/brand.py` while `engine/resolve.py` still imports it, so its server cannot start anywhere: it exits at import with `ModuleNotFoundError: No module named 'engine.brand'`. It fails because the server cannot start at all, not because of something Lambda forbids, and it is not shown to be the newest commit that fails. No commit was made to `rnv-color-mcp` to make one fail.
- **Fails:** `image`, at its step **Probe it (Python 3.13)**. The server exits at import, so every probe fails and the last line is `probe: 0 passed, 8 failed`. A commit whose image does not even build fails one step earlier, at **Build the image**. That is still before AWS, but it is not the gate this run is meant to show.
- **Passes:** `pr / terraform`, `pr / trivy` and `pr / plan`.

### 4. A wrong expected anchor: passes every check, fails after the apply (#7, reverted by #8)

- **Branch:** `sabotage-live-probe`
- **Edit:** `.github/workflows/deploy.yml`, line 286, `            --expect-brand-gold '#d2bc93' \` becomes `            --expect-brand-gold '#d2bc94' \`.
- **Passes, before the merge:** every check. No check before a merge reads that line: `image` and the deploy run's earlier probes use `probe.py`'s default.
- **Fails, after the merge:** the deploy run, at its step **Probe the function URL**, with a line beginning `FAIL  convert_color('brand gold'): convert_color('brand gold') did not answer #d2bc94: expected #d2bc94, got #d2bc93`, and the last line `probe: 7 passed, 1 failed`. The apply before it changed nothing: the function is the one already deployed, still answering `#d2bc93`.
- **Then:** GitHub's **Revert** on the merged pull request, merged in turn. Its deploy run must be green.
