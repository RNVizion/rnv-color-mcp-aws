# rnv-color-mcp-aws

The second deployment of [rnv-color-mcp](https://github.com/RNVizion/rnv-color-mcp): the same server, built into a container image and run on AWS Lambda behind the AWS Lambda Web Adapter. The first deployment is the Hugging Face Space, which remains the public one. This deployment's address is not published.

This repository holds no server code. It builds `rnv-color-mcp` at the commit in [`app/PIN`](app/PIN) and never changes it. If the server needs a change to run this way, that change belongs to `rnv-color-mcp`'s owner and is not made here.

## What is here

| Path | What it is |
|---|---|
| `app/Dockerfile` | The image: `python:3.13-slim` by its index digest, the Lambda Web Adapter 1.1.0, `rnv-color-mcp` installed as root from the build context, and stateless JSON-response HTTP with palettes in `/tmp` |
| `app/PIN` | The `rnv-color-mcp` commit the image is built from: one line, its first 7 characters, a space, then all 40 |
| `scripts/probe.py` | Probes a running image from outside, using the standard library only. Prints one line per probe and ends with `probe: N passed, M failed`. With `--auth RESOURCE` it probes the server's own auth as well, with tokens it reads from the environment. With `--compare-tools A B` it compares two servers' `tools/list` instead |
| `scripts/test_probe.py` | The probe's tests, run against a stand-in server, showing that each probe can fail |
| `scripts/mint_token.sh` | Mints a token for the server's own auth with `openssl` alone: RS256, ten minutes, the scopes it is given. The signing key is read from file descriptor 3, never an argument or a file |
| `scripts/test_mint_token.sh` | The token script's tests, against keys they make and remove |
| `.github/workflows/image.yml` | Runs on every pull request and every push to `main`: builds the image, runs it as Lambda would, tests the pin's reader, the redactor, the issue-body check, the probe and the token script, and probes the image twice, auth off and auth on (against a key pair made in the job and thrown away). Where a pull request moves `app/PIN`, its summary also lists the tools the bump adds, removes and changes (information, not a gate) |
| `bootstrap/` | The one configuration applied by hand: the state bucket, GitHub's OIDC provider, the plan, deploy and function roles, and the ECR repository. See *Bootstrap, once* |
| `.github/workflows/pr.yml` | Runs on every pull request: `terraform fmt`, `init`, `validate` and `tflint` with no AWS access (`terraform`); `trivy config` in a job with no AWS and no token (`trivy`); then `terraform plan` of `bootstrap` and `stack` with the plan role over OIDC, no key stored anywhere (`plan`). `plan` runs only for a pull request from a branch of this repository that its owner opened and pushed; any other fails at its first step and says why |
| `stack/` | The service: the Lambda function, its function URL, the URL's two permissions and its log group. See *The service* |
| `.github/workflows/deploy.yml` | Runs on every push to `main`: builds and probes the image (auth off, then auth on with a thrown-away key), pushes it, applies `stack/` with the deploy role, probes the live URL with tokens it mints, and plans again |
| `.github/workflows/drift.yml` | Runs every Monday at 14:17 UTC, and when dispatched: the warnings. It plans `bootstrap` and `stack` with the plan role and reads ECR's scan findings for the deployed digest, then reads `rnv-color-mcp`'s `main` against the pin, the base's tag against its pinned digest, and the days since the last commit. It keeps one issue open per thing found, and gates nothing. See *The warnings* |
| `scripts/image_tag.sh` | Prints the image's tag: what it was built from |
| `scripts/read_pin.sh` | The one reader of `app/PIN`: prints its short and full commit, or refuses the line and says why. `image.yml`, `deploy.yml` and `image_tag.sh` read the pin through it alone, so a line one of them refuses, all of them refuse |
| `scripts/test_read_pin.sh` | The reader's tests, run by `image.yml` before it reads the pin |
| `scripts/redact_plan.sh` | The one redactor: reads text on standard input and prints it with every Lambda function URL replaced by its hostname's shape (`<url-id>.lambda-url.<region>.on.aws`), whatever its id, and the state's own URL id, the state bucket's name and any twelve digits standing alone (the account's number) replaced by `<url-id>`, `<state-bucket>` and `<account>`. It takes `TF_STATE_BUCKET` and `URL_ID` from its environment, never as arguments, and refuses an empty `TF_STATE_BUCKET`, printing nothing. `pr.yml`, `deploy.yml` and `drift.yml` send everything Terraform prints through it, and every AWS CLI call's error text and any answer of AWS's they print, to the log and the summary alike, and hold no redaction of their own |
| `scripts/test_redact_plan.sh` | The redactor's tests, on made-up text alone and with no AWS, run by `image.yml`. They also fail if a workflow holds a redaction of its own |
| `scripts/check_issue_body.sh` | The one check of an issue body: reads it on standard input and prints it as it came where it names no function URL (by its hostname's shape), no ARN, no twelve digits standing alone and not the state bucket's name, with the run's own link taken out first. Where it names any of them, or `TF_STATE_BUCKET` is empty, it prints none of it and exits 1. It takes `TF_STATE_BUCKET` from its environment, never as an argument. `drift.yml` sends each body through it where the body is made, and again before the body is published |
| `scripts/test_check_issue_body.sh` | The check's tests, on made-up text alone and with no AWS, run by `image.yml`. They also fail if a workflow holds a check of its own, writes an issue body the check did not pass, or leaves an AWS CLI call's error text to the log |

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

The probe's own tests need nothing but Python, and the token script's need bash and `openssl` (Git Bash on Windows has both):

```
python scripts/test_probe.py
bash scripts/test_mint_token.sh
```

## How this image differs from rnv-color-mcp's own Dockerfile

`rnv-color-mcp`'s Dockerfile was written for its Hugging Face Space. It creates a uid-1000 `user`, installs with `pip install --user` into that user's home, and keeps palettes at `/home/user/app/data/palettes.json`. This image installs as root into the system site-packages and is run as `--user 993:990`. Palettes go to `/tmp/palettes.json` and are not durable without `HF_TOKEN`. It also sets `FASTMCP_STATELESS_HTTP`, `FASTMCP_JSON_RESPONSE` and the adapter's readiness path.

## Bootstrap, once

`bootstrap/` makes, in us-east-2, everything CI needs to reach AWS with no stored key:

- **the state bucket**, `rnv-color-mcp-aws-state-` and a suffix AWS adds: versioned, encrypted, public access blocked, TLS required;
- **GitHub's OIDC provider**;
- **the plan role**, which reads and writes nothing. It is trusted by this repository's pull requests, and (Session 7) by `drift.yml` alone on `main`: see *The warnings*;
- **the deploy role**, trusted by this repository's GitHub Environment `deploy` alone (Session 6, Amendment A): `deploy.yml`'s job names that environment, which allows deployments from `main` alone, so the role's subject is `…:environment:deploy` and GitHub refuses a job of any other branch that names it before it starts. The role which may do only what the stack does: the function `rnv-color-mcp-aws`, its URL and permissions, its log group, a push to the ECR repository, `iam:PassRole` on the function's role, and the stack's state with its lock. It cannot change IAM, nor anything bootstrap made;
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

Two more, for the server's own auth (Session 6), are not from Terraform. They are a key pair Chris makes on his own PC with `openssl` (RSA 2048), never in a dashboard or by an agent. Each file is pasted whole into its secret, and both files are deleted afterwards. The signing key is kept in his password manager if he keeps it anywhere:

| Secret | Where | What it is | Given to |
|---|---|---|---|
| `RNV_AUTH_PUBLIC_KEY` | a repository secret | `public.pem`, from `openssl pkey -in signing.pem -pubout` | the stack's input `auth_public_key`, in `pr.yml`'s `plan` and in `deploy.yml` |
| `RNV_AUTH_SIGNING_KEY` | **a secret of the environment `deploy`**, never a repository secret | `signing.pem`, from `openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048` | **one step of `deploy.yml` alone**, *Probe the function URL, auth on*, which mints the live probe's tokens with it. Never `pr.yml` or `image.yml` |

**The environment `deploy`** (Settings, Environments): deployments from the branch `main` alone (*Selected branches and tags*, the rule `main`), no reviewers, no wait timer. A repository secret is given to any workflow that names it, a pull request's changed workflow among them; an environment's secret is given only to a job that names the environment, and GitHub refuses that job unless it runs on `main`. So `main` alone is GitHub's rule, not the workflow's text. `deploy.yml`'s first step refuses to go on when the signing key is not set there, before anything is built or applied: it reads `HAS_SIGNING_KEY`, which is `true` or `false` and never the key. If `RNV_AUTH_SIGNING_KEY` was ever saved as a repository secret, delete it there: a repository secret is still given to a workflow that names it, wherever the environment's copy is.

`stack/` refuses a public key that is not RSA 2048 in PEM, and its input is sensitive, so a signing key pasted into the wrong secret is refused without being printed.

## The service

`stack/` makes, in us-east-2:

- **the function** `rnv-color-mcp-aws`: the image from ECR **by digest**, `x86_64`, 1024 MB, a 30-second timeout, run as the role `rnv-color-mcp-aws-fn` (made by bootstrap, read here by name), with the same environment the image sets (stateless JSON-response HTTP, palettes in `/tmp`, port 7860, the adapter's readiness path). No reserved concurrency: the account's limit of 10 leaves none to reserve;
- **the server's own auth, on** (Session 6): `RNV_AUTH=1`, `RNV_AUTH_PUBLIC_KEY`, and `RNV_AUTH_BASE_URL` and `RNV_AUTH_AUDIENCE` naming the function URL and that URL with `/mcp`. `RNV_AUTH_ISSUER` is left at the server's default, `https://rnvizion.dev`. These are `rnv-color-mcp`'s own variables. Every call to `/mcp` needs a token signed by Chris's key, for this URL. A `read` token sees every tool except `save_palette`, which needs `write`. The readiness path `/.well-known/glama.json` and the protected-resource metadata, `/.well-known/oauth-protected-resource/mcp`, answer with no token;
- **its function URL**, auth `NONE` at AWS's level, buffered. Anyone can reach it, and the server refuses a call that has no token;
- **the two permissions** a new function URL needs, or callers get 403: anyone may call the URL while its auth type is `NONE`, and anyone may invoke the function **only through the URL**;
- **its log group** `/aws/lambda/rnv-color-mcp-aws`, kept 14 days, made before the function so Lambda never makes it.

Its state is `stack/terraform.tfstate` in the state bucket, locked while it changes. It takes three variables, which the workflows give and which are never written in a file:

- `image`, the digest the function runs;
- `auth_public_key`, from the secret `RNV_AUTH_PUBLIC_KEY`;
- `auth_url`, the function URL without its trailing slash.

The function cannot name its own URL in the plan that makes the URL, so the workflows read `function_url` from the stack's state before they plan or apply, mask it, and pass it as `auth_url`. The URL lasts as long as its resource is not replaced. If a change would replace it, the plan says so. The deploy run then refuses after the apply, and a second run applies the new URL. Because of this, the workflows need a function URL in the state: after a teardown, the stack cannot be deployed again by them as it stands. `auth_url` and `auth_public_key` are sensitive, so a plan names the four `RNV_AUTH*` variables and prints none of their values except `RNV_AUTH`'s `1`.

### How a merge deploys it

A merge to `main` runs `deploy.yml`. It runs one deploy at a time and never cancels one that is in progress. The run:

1. clones `rnv-color-mcp` at the commit in `app/PIN`, builds the image, runs it read-only as Lambda would, and probes it. Then it runs the same image with auth on, against a key pair made in that step and removed by it, and probes it with `--auth`. If any probe fails, nothing reaches AWS;
2. names the image by what it was built from, `<the pin's first 12>-<the Dockerfile's SHA-256, its first 12>` (`scripts/image_tag.sh`). If ECR already holds that tag, the image is not pushed again: tags are immutable, so that tag is already this pin and this Dockerfile. Otherwise it pushes the tag. Either way it deploys **the digest ECR reports for the tag**;
3. pulls that digest from ECR, runs it read-only as Lambda would, and probes it. The tag binds the pin and the Dockerfile, not the bytes they build, so the digest is probed itself whether or not this run pushed it. If any probe fails, nothing is applied;
4. reads the function URL from the stack's state, then applies `stack/` with the deploy role, naming that URL as the function's audience. If the apply replaced the URL, the run fails and says so;
5. mints three tokens with `scripts/mint_token.sh` and the signing key, each good for ten minutes and masked as soon as it exists: `read write` and `read` for this URL, and `read write` for another URL. Then it runs `scripts/probe.py --auth` against the function URL. It waits past a 403 while a new URL's permissions take effect;
6. compares the `tools/list` of the digest running locally, auth off, with the URL's, asked with the `read write` token: names, descriptions and input schemas. Any difference fails the run;
7. plans `stack/` again, which must show no changes.

On a pull request, `pr.yml` plans `stack/` against the image the merge would deploy, with the function URL read from the state as `auth_url`. If ECR holds this commit's tag, it plans against that image. If not (a new pin or a new Dockerfile), it plans against the image deployed now. Before the first deploy, it plans against the tag the merge will push. The plan's summary says which of the three it used. The plans of `bootstrap` and `stack` reach the job's log and its summary only through `scripts/redact_plan.sh`, so no function URL is published, not even one the state does not hold; GitHub's masks stay as a second layer. The plan role reads the state, and the plan runs the pull request's own Terraform, so `plan` runs only for the owner's own pull request from a branch here (above).

### How to read the deploy run

Open the newest run of `deploy.yml` on `main`. Its summary is a table:

| Row | What it should say |
|---|---|
| Image tag | the tag above |
| Probe, the image built here, before AWS | `probe: 8 passed, 0 failed` (auth off) |
| Probe, the image built here, auth on, a key thrown away | `probe: 11 passed, 0 failed` |
| Digest deployed | `sha256:...`, and whether this run pushed it |
| Probe, the digest to deploy, before the apply | `probe: 8 passed, 0 failed` (auth off) |
| Apply | `applied` |
| Function URL | *not written here*, and where to read it |
| Probe, function URL, auth on | `probe: 11 passed, 0 failed` |
| First answer, function URL | `first answer after N.NNs`: the cold start, the first request after a deploy |
| Auth, no token | `PASS: 401, its challenge (x-amzn-Remapped-www-authenticate) names the resource_metadata ...`: the metadata at this URL, under the header's renamed name (below) |
| Auth, GET /.well-known/oauth-protected-resource/mcp | `PASS: 200`, naming the resource the tokens are minted for |
| Auth, a read token | `PASS: N tools, convert_color among them, save_palette not` |
| Auth, a token for another audience | `PASS: 401` |
| tools/list, URL (read write token) and image | `the same (N tools)` |
| Second plan | Terraform's last line: `and found no differences, so no changes are needed.` |

With auth on, the probe's eleven are D5's four cases above, then today's probe with the `read write` token: the metadata's 200 stands where auth off has its 404. Every one of the four fails against a server with auth off, so the probe cannot pass if auth is off. Where a server's answer quotes a token, the probe prints `<token>` in its place.

**The live *no token* line reads a renamed header.** A Lambda function URL, as API Gateway does, renames a 401's `WWW-Authenticate` to `x-amzn-Remapped-www-authenticate` on its way out, so the server's challenge reaches a caller under that name. On a function URL's address (`*.lambda-url.<region>.on.aws`) alone, the probe reads the challenge from `WWW-Authenticate`, or where that is absent from the renamed header, and its line names the header it read; the challenge is held to the same checks under either name (Bearer, `resource_metadata` naming the metadata at the resource's base). The image probed before AWS is read from `WWW-Authenticate` alone, so the server itself is still held to sending it (Amendment B).

The run's job names *deploy* as its environment; without it, the deploy role refuses the run.

Under the table are the apply's and the second plan's output, as `scripts/redact_plan.sh` leaves them, and the job's log gets the same: every function URL replaced by its hostname's shape, `<url-id>.lambda-url.<region>.on.aws`, and the account's number, the state bucket's name and the state's URL id by `<account>`, `<state-bucket>` and `<url-id>`. The digest and the tag carry none of them.

**The function URL is not written in this repository, nor in any run's log or summary.** The stack's output is sensitive, so Terraform prints `(sensitive value)`; the workflows read it from the state and mask it before anything can print it, and send what Terraform prints through `scripts/redact_plan.sh`, which takes out any function URL by its hostname's shape, so a URL the state does not hold (a replaced one, or one changed in the console) is taken out too. Read it in CloudShell:

```bash
aws lambda get-function-url-config --function-name rnv-color-mcp-aws --region us-east-2 --query FunctionUrl --output text
```

It is written in no record: CloudShell is the one place to read it.

## The warnings

`drift.yml` runs every Monday at 14:17 UTC, and whenever it is dispatched. It looks for four things that only a person can drain, plus the fuse. **It warns and gates nothing.** Nothing waits on it, and it changes nothing in AWS.

Each warning is an **issue**, one per kind, titled by it. A run opens the issue when it finds the thing, replaces its body with that run's finding each week, and comments and closes it when a run finds the thing gone. The issue list is the signal: an open issue with one of these titles is something to do.

| Issue | What it means | How to clear it |
|---|---|---|
| `drift: stack` | `terraform plan -detailed-exitcode` of `stack/` exited 2: the function, its URL, its permissions or its log group no longer match the code. A change made by hand in the console shows up here. The body names the resources and the attributes that changed, never their values | Put the console change back, or apply the code: re-run `deploy.yml`'s last run on `main` |
| `drift: bootstrap` | The same for `bootstrap/`: the roles, the OIDC provider, the bucket or the ECR repository no longer match the code. It also shows a merged change to `bootstrap/` that has not been applied in CloudShell yet | Put it back, or apply `bootstrap/` in CloudShell (*Apply a change to bootstrap*, below) |
| `pin behind` | `rnv-color-mcp`'s `main` is ahead of `app/PIN`. The body lists the commits since the pin by hash, the phases their titles name by number, and a link to the comparison on GitHub, where the titles are. It does not quote the titles. The Build Runbook's phase list is the authority for the phases | Move the pin (*How to move the pin*) |
| `base behind` | The tag `app/Dockerfile`'s `FROM` names (`python:3.13-slim`) now names another index on Docker Hub than the digest pinned: a rebuilt base | Read the new digest by hand from Docker Hub, and move `FROM` and `PROBE_RUNNER` (in `image.yml` and `deploy.yml`) to it by a pull request |
| `scan findings` | ECR's scan of the digest the function runs found something. The body counts the findings by severity and names the critical and high ones by their CVE or GitHub advisory id. It does not name their packages or versions, which are on the image's page in ECR's console. They are as of ECR's scan on push: the run starts no scan | Deploy an image without them, by moving the pin or the base |
| `fuse` | 45 days or more have passed since the last commit on `main`. GitHub disables a public repository's schedules after 60 days without activity, and this run would then stop without saying so | Land any commit on `main` by a pull request. If the schedule was already disabled, enable it again on the workflow's page |

**Green and red.** A run is green when it read everything, whatever it found. It is red when it could not read something, and the failed job's log and summary say what. A kind the run could not read is left as it was: its issue is not opened, updated or closed. *Unknown* never looks like *nothing to report*.

**Only the run's own issues.** The run touches only issues that `github-actions[bot]` opened. Anyone can open an issue in a public repository, under any title, and the run never rewrites or closes such an issue. No issue body carries the account's number, the state bucket's name or a function URL. Three things keep them out (Codex's D5 findings):

- **The plan is redacted before it is printed anywhere**, by `scripts/redact_plan.sh`, the same redactor as `pr.yml`'s and `deploy.yml`'s. Every function URL is replaced by its hostname's shape (`*.lambda-url.<region>.on.aws`), not only the one the state holds, so a plan that would replace the URL does not publish the new one. The state bucket's name, and any twelve digits standing alone (the account's number in an ARN or ECR's host) are replaced too. The job's log and the run's summary both get the redacted plan.
- **Issue bodies carry structured fields, not free text from outside.** These are commit hashes, phase numbers, severity counts, CVE and advisory ids, digests and dates. Commit titles and package metadata are not quoted.
- **Every body is checked where it is made, and again before it is written**, by `scripts/check_issue_body.sh`. A body naming a function URL, an ARN, twelve digits standing alone or the state bucket's name is withheld. `drift`, `findings` and `currency` each check their body before it becomes a job output, so a body they refuse is never handed on, and GitHub never prints it in the `issues` job's log. `issues` checks each body once more before it writes it. Either way the issue is still opened or kept, says its text was withheld, and links the run. `currency` and `issues` hold the repository secret `TF_STATE_BUCKET` for this check alone, and no AWS credential.

### Its jobs

| Job | AWS | What it does |
|---|---|---|
| `drift` | the plan role, by OIDC | Installs Terraform as `pr.yml` does (1.17.2, checked against HashiCorp's signed sums and the zip's pinned SHA-256; providers from the lock, `-lockfile=readonly`). Then it plans `bootstrap` and `stack` with `-detailed-exitcode -lock=false`. The stack is planned as `deploy.yml` leaves it: the digest the stack's state says is deployed, `auth_public_key` from the repository secret `RNV_AUTH_PUBLIC_KEY`, and `auth_url` read from the state and masked |
| `findings` | the plan role, by OIDC | Reads the digest the function runs from Lambda, and ECR's scan findings for it |
| `currency` | none, and no `id-token` | Reads `app/PIN` with `scripts/read_pin.sh` and counts `rnv-color-mcp`'s commits on `main` since it. Asks Docker Hub which index the base's tag names today. Counts the days since `main`'s last commit. Its three steps hold `TF_STATE_BUCKET` for the body check alone |
| `issues` | none, and no `id-token` | The only job that may write issues (`issues: write`, and `contents: read` to clone this repository for the check). It runs on `main` alone, after the other three, and withholds any body that names what must not be published |

No job names the environment `deploy`, and none is given `RNV_AUTH_SIGNING_KEY`: both stay `deploy.yml`'s alone.

### How to dispatch it

Actions, **drift**, **Run workflow**, then pick the branch.

- **On `main`:** all four jobs run, and the issues are written.
- **On any other branch:** `drift`, `findings` and `issues` are skipped, and `currency` runs alone as a dry run. Its summary says so, and reports what it found (for example *pin behind by 1* on a branch whose `app/PIN` is one commit back), but **no issue is opened or closed**. The plan role trusts `drift.yml` on `main` alone, so a branch could not plan even if it tried.

### Why the plan role trusts it

Before Session 7, the plan role trusted this repository's pull requests alone. A weekly plan runs on `main`, so the role's trust gained a second statement (`bootstrap/iam.tf`, `DriftOnMain`). That statement requires **both** of these:

- the subject `repo:RNVizion@<owner id>/rnv-color-mcp-aws@<repository id>:ref:refs/heads/main`, the immutable form this repository's tokens carry. Every job on `main` that names no environment gets this subject, whatever its workflow;
- `token.actions.githubusercontent.com:job_workflow_ref` equal to `RNVizion/rnv-color-mcp-aws/.github/workflows/drift.yml@refs/heads/main`. This names the file the job is defined in, so no other workflow on `main` gains the plan role. IAM takes this key in a trust policy for GitHub's tokens (the IAM User Guide, *Available keys for AWS OIDC federation*, GitHub's tab, read 10 December 2026). So the fallback the plan held ready, a GitHub Environment `drift`, is **not used**, and no environment `drift` needs to be made.

`deploy.yml`'s job names the environment `deploy`, so its subject is `…:environment:deploy` and this statement does not admit it. The repository's OIDC subject is never customized: that would change `deploy`'s and `pr`'s subjects too. `drift.yml` takes no `workflow_call`, so no other workflow can run its jobs as its own. The role also gained `ecr:DescribeImageScanFindings` on the one repository, for `findings`.

### Apply a change to bootstrap

The deploy role cannot change anything bootstrap made, so a merged change to `bootstrap/` is applied by hand, in CloudShell, with the admin session. `pr / plan` shows it beforehand as a change to `bootstrap`. Until it is applied, `drift.yml` on `main` shows it as `drift: bootstrap`. For Session 7's change, the plan role cannot be assumed by `drift.yml` until it is applied, so `drift` and `findings` stay red until then.

With Terraform installed as in *Put Terraform in CloudShell*, region US East (Ohio):

```
export PATH=~/bin:$PATH TF_DATA_DIR=/tmp/tf-bootstrap
B=<the state bucket, from the repository secret TF_STATE_BUCKET>
git clone -q https://github.com/RNVizion/rnv-color-mcp-aws && cd rnv-color-mcp-aws/bootstrap
git log -1 --format=%h
terraform init -input=false -lockfile=readonly -backend-config="bucket=$B"
terraform plan -input=false -out=change.plan
```

The commit `git log` prints must be `main`'s head. For Session 7, the plan must **change in place** the plan role (its trust and its description) and its policy, `plan-read-only`, and **add or destroy nothing**: `Plan: 0 to add, 2 to change, 0 to destroy.` Then:

```
terraform apply change.plan
rm change.plan
```

Then dispatch `drift.yml` on `main`: `drift` and `findings` must now be green.

## Decisions

The build plan's decisions as built, and the session that built each. Where what was built differs from what the plan first said, the row says so.

| # | Decision | As built | Session |
|---|---|---|---|
| 1 | Where the Terraform lives | This repository, apart from `rnv-color-mcp`: a push to that repository's `main` deploys its Space, so Terraform there would make every infrastructure change a Space deploy | 0 |
| 3 | The tool | Terraform 1.17.2, fetched from HashiCorp and checked against its signed sums; the AWS provider's versions locked in `.terraform.lock.hcl` | 2 |
| 4 | Compute | Lambda, from a container image, with the Lambda Web Adapter (1.1.0, by digest), behind a function URL | 1, 3 |
| 5 | The server's code | Unchanged: `python server.py`, with `FASTMCP_STATELESS_HTTP` and `FASTMCP_JSON_RESPONSE` set in the environment | 1 |
| 6 | Palettes | In `/tmp`, with no Hugging Face token: every save answers `durable: false` | 1 |
| 7 | Auth | The server's own auth is **on** (the build plan's Phase 5): a token signed by Chris's key, for the function URL. The function URL stays `NONE` at AWS's level, so the server refuses, not AWS. Tokens for the probe are minted in the deploy run and last ten minutes | 3, 6 |
| 8 | Terraform state | One S3 bucket for `bootstrap/` and `stack/`, versioned, private, TLS only, locked with `use_lockfile`. Encrypted with S3's own keys (SSE-S3), not a KMS key: see *trivy's one exception* below | 2 |
| 9 | CI's access to AWS | GitHub OIDC, no stored key. The plan role is trusted by this repository's pull requests (and plans only the owner's own, from a branch here); since Session 7, also by `drift.yml` alone on `main`, by its subject and its `job_workflow_ref` together. The deploy role is trusted by `main` alone, protected before the role existed; since Session 6, by the environment `deploy`, which GitHub allows from `main` alone and which alone holds the signing key | 2, 3, 6, 7 |
| 10 | Third-party actions | None in any workflow, which is stricter than the plan's *pinned to a full commit SHA*. `trivy` runs in a job with no `id-token` and no AWS | 2, 4 |
| 11 | Region | `us-east-2`, not the plan's first `us-east-1` | 2 |
| 12 | The account | A new account on AWS's free plan | 0 |
| 13 | The image | Built in CI at the commit in `app/PIN`, tagged by the pin and the Dockerfile, pushed to ECR with immutable tags, deployed by digest; the last 10 images kept | 1, 3 |
| 14 | The account's details | Repository **secrets**, not variables as the plan first said, and masked in every log | 3 |
| 15 | What the probe asserts | What the server is, not how many tools it has: the URL's `tools/list` against the same digest run locally; `convert_color("brand gold")` answers `#d2bc93`; `save_palette` answers `durable: false`; requests with no session; three paths' statuses | 1, 3 |
| 16 | How the pin moves | By a pull request alone (*How to move the pin*). (b) Every pull request builds the image at the pin and probes it as Lambda would run it; (d) a pull request that moves the pin also prints the tools it adds, removes and changes, which is information and not a gate | 3, 4 |
| 17 | The function's environment | As the image sets it: the two FastMCP settings, palettes in `/tmp`, port 7860, the adapter's readiness path `/.well-known/glama.json`, buffered invoke mode. Since Session 6, also `RNV_AUTH`, `RNV_AUTH_PUBLIC_KEY`, `RNV_AUTH_BASE_URL` and `RNV_AUTH_AUDIENCE` | 1, 3, 6 |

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

The pin moves only by a pull request, and a merge deploys it. Move it after a Dependabot security pull request merges on `rnv-color-mcp`: until then, the image here still carries the old lock. ECR's scan on push warns of a known vulnerability in the deployed image, but it gates nothing. The weekly `drift.yml` reports both: the issue `pin behind` lists the commits on `rnv-color-mcp`'s `main` since the pin, and `scan findings` lists what ECR found in the digest deployed (*The warnings*).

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
terraform destroy -input=false -var "image=$(terraform output -raw image_digest)" \
  -var "auth_url=$(terraform output -raw function_url | sed 's:/$::')" \
  -var "auth_public_key=$(aws lambda get-function-configuration --function-name rnv-color-mcp-aws --region us-east-2 --query Environment.Variables.RNV_AUTH_PUBLIC_KEY --output text)"
```

The two `auth_` values are only there because the stack requires them. A destroy does not use them. The plan must **destroy** the function, its URL, its two permissions and its log group, and nothing else. The function URL stops answering.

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

The plan must **destroy** everything *Bootstrap, once* lists, and nothing else. If ECR holds no image, skip its two lines. Afterwards, delete the four repository secrets and the environment `deploy`, which takes its secret with it. The budget, the root user's MFA and the account stay, because they were never Terraform's.

Do this at the first of AWS's emails before the free plan ends, unless the account is upgraded instead.

### Accepted

Codex CLI's reading of Session 6 (its findings 2 and 3) found two things that stand as they are:

- **A token outlives a run that ends early**, for at most ten minutes from its minting: it is held to this function's audience, and is masked in the log. What a server's answer quotes of a token is replaced by `<token>` before `probe.py` prints it, cut short or whole.
- **The function URL is read from the stack's state, checked only for this region's shape**, so another function URL of this region already in the state would pass. The state is written by the deploy role alone, and the deploy run reads the URL again after the apply and fails where it changed.

And one from the live deploy run (Amendment B):

- **On the function URL, a 401's challenge is renamed** to `x-amzn-Remapped-www-authenticate`, so a client that finds the server's auth only by a 401's `WWW-Authenticate` does not see it there. The metadata at `/.well-known/oauth-protected-resource/mcp` answers with no token and names it, and a client that asks it finds the auth.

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
