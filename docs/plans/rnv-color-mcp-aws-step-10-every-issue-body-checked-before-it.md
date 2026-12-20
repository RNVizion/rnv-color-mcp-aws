# Plan: rnv-color-mcp-aws step 10, every issue body checked before it is shown, and every AWS error redacted

**Status:** drafted 20 December 2026 in the Color MCP well's conversation, on Chris's words of that day (*we can plan these 3*, T11, T12 and T13); approved only by its Approval block.
**Built from:** `rnv-color-mcp-aws@dc678fb`, GitHub's `main`: `.github/workflows/drift.yml`, `deploy.yml`, `pr.yml` and `image.yml`, `scripts/redact_plan.sh` and `scripts/test_redact_plan.sh`, and the README's *What is here* and the drift section, each read where it prints, redacts or checks · the deployment record rev 8 in `_directorate@f955c09` · the vault at `rnv-vault@cba1e49`: the things to do T11, T12 and T13.

## 1. What it delivers

One pull request on `RNVizion/rnv-color-mcp-aws`, from the branch `step-10-checked-before-shown`, which answers T11, T12 and T13:

1. **No issue body is shown before it is checked** (T11). Today the `issues` job of `drift.yml` is handed each body in its step's `env:`, which GitHub prints in the log before the step's `leaks()` reads it. After this, each job that makes a body checks it itself, before it becomes a job output, with one script; the `issues` job checks it again with the same script.
2. **ECR's answer is never printed raw** (T12). Where ECR answers with something that is not a digest, `deploy.yml` and `pr.yml` print that answer through `scripts/redact_plan.sh`.
3. **Every AWS CLI call's error text goes through the redactor** (T13). That covers `aws ecr get-login-password` in `deploy.yml` and `aws lambda get-function` in `drift.yml`, and two more of the same kind found while reading for this plan (section 2).

Nothing a caller sees changes. `stack/`, `bootstrap/`, `app/`, the pin and the secrets stay as they are. The deploy on the merge applies nothing: the app folder is unchanged, so its image's tag is already in ECR.

## 2. Measured first

Read at `dc678fb`, 20 December:

- **T11, `drift.yml`, job `issues`.** Its one step's `env:` (lines 613 to 623) holds the six bodies, `DRIFT_BOOTSTRAP_BODY` to `FUSE_BODY`, from the outputs of `drift`, `findings` and `currency`. `leaks()` (line 642) is defined inside that step's script and is the only check. The `issues` job has `issues: write` alone, clones nothing, and holds `TF_STATE_BUCKET` for that check.
- **The bodies are made** in `drift` (line 262, `output "${d}_body"`), `findings` (line 420) and `currency` (lines 508, 560, 587). `drift` and `findings` hold `TF_STATE_BUCKET`, the latter in its `read` step alone. `currency` holds no secret. Its bodies are built from structured fields alone. The pin body holds commit hashes, `Phase n` numbers taken from the titles, and a link built from two hashes; it does not quote the titles (lines 482 to 487, and the README's drift section). The base and fuse bodies hold digests, dates and counts.
- **Every job but `issues` already clones this repository as `aws/`**, so `aws/scripts/` is there to call.
- **No workflow uses an action** (`uses:` appears nowhere). The README's table row 10 says so as a rule. T11's suggested fix, artifacts, needs `actions/upload-artifact` and `actions/download-artifact`. Also, a public repository's artifacts can be downloaded by any signed-in GitHub user, so an artifact keeps a body out of the log but not out of public view.
- **T12.** `deploy.yml` line 277 and `pr.yml` line 346 each print `ECR gave no digest for <tag>: $digest`, with ECR's answer as it came. Both jobs hold `TF_STATE_BUCKET`, so the redactor can run there.
- **T13.** `deploy.yml` line 261: `aws ecr get-login-password | docker login …` has no redirect, so the error text of either reaches the log as it comes. `drift.yml` line 351: `aws lambda get-function` has no redirect either.
- **Two more of the same kind, found reading for this plan:**
  - `deploy.yml` line 272: after a push, `digest=$(digest_of "$TAG")` sends `describe-images`' error text straight to the log. Only the first call (line 267) is redirected.
  - `drift.yml` line 366: where a scan is not complete, ECR's `imageScanStatus.description`, free text, is printed as it comes.
- **Every other AWS CLI call** in the four workflows sends its error text to a file under `$RUNNER_TEMP` that is printed through `scripts/redact_plan.sh`.

**Not measured:** a run's log, which the agent cannot see. That GitHub prints a step's `env:` comes from Codex CLI's reading of 17 December, as T11 records. GitHub skips a job output that holds a value masked in its job. That would cover an account number or the state's URL in a body, but not a URL the state does not hold, nor any ARN; this plan does not rely on it.

## 3. What it changes in the rules

None. Row 10 of the README's table, no actions in any workflow, stands.

## 4. Decisions

| # | Decision | Recommended | Why | Chris |
|---|---|---|---|---|
| D1 | **One check, `scripts/check_issue_body.sh`:** `leaks()` moved out of `drift.yml` whole: a function URL by its host's shape, an ARN, twelve digits standing alone and the state bucket's name, with this run's own link taken out first. It reads the body on standard input and `TF_STATE_BUCKET` from its environment, never as arguments. It prints the body and exits 0 where it is clean. Where it is not clean, or `TF_STATE_BUCKET` is empty, it prints nothing of it and exits 1 | **Yes** | One copy, as Session 8 made one redactor: two copies of a check drift apart | |
| D2 | **Checked where it is made:** `drift`, `findings` and `currency` each send a body through the script before writing it as an output. A body it refuses is never written; the job writes `<kind>_withheld=true` in its place. The `issues` job writes the withheld text it writes today for such a kind | **Yes** | Then what the `issues` job's `env:` shows has already passed the check. This is T11's fix without an action | |
| D3 | **Not artifacts** | **Yes** | They need two actions against row 10. A public repository's artifacts are public too, so they keep a body out of the log, not out of view | |
| D4 | **`currency` is given `TF_STATE_BUCKET`** in its `pin`, `base` and `fuse` steps alone, for the check | **Yes** | Its bodies are structured fields alone, so the check should always pass there. But D1's script refuses an empty bucket, and a second mode that skips the bucket is the kind of copy D1 avoids. One check, the same for every body, also holds if a later edit adds free text. It is a name, not a credential, and `currency` still holds no AWS and no id-token | |
| D5 | **The `issues` job keeps a second check,** with the same script. To call it, the job clones this repository as the others do, which needs `contents: read` added beside `issues: write` | **Yes** | It is the last thing before an issue is public. The repository is public, so reading it grants nothing new | |
| D6 | **ECR's answer that is not a digest** (`deploy.yml` 277, `pr.yml` 346) is printed through `scripts/redact_plan.sh`, its first 500 bytes alone. Where the redactor refuses, the step says the answer is not printed | **Yes** | T12. The answer helps whoever reads the failure, so it is redacted rather than dropped | |
| D7 | **Every AWS CLI call's error text to a file, then through the redactor:** `get-login-password` and `docker login` (`deploy.yml` 261), `get-function` (`drift.yml` 351, which also gains *Scan findings: not read: Lambda refused* in the summary), and the second `digest_of` (`deploy.yml` 272). The step still fails on the call's own exit code | **Yes** | T13, and the one line of its kind it did not name | |
| D8 | **ECR's scan-status description** (`drift.yml` 366) through the redactor too | **Yes** | The same kind as T12: free text from AWS, printed only when something is unexpected | |
| D9 | **Tests, `scripts/test_check_issue_body.sh`,** run by `image.yml` beside the redactor's, on made-up text alone: each of the four refused; this run's own link let through; a digest whose hex holds twelve digits let through; an empty `TF_STATE_BUCKET` refused with nothing printed; no workflow holding a `leaks()` of its own; no job output named `*body` written except through the script; and every `aws` CLI call in `.github/workflows` sending its error text to a file | **Yes** | They hold the fix in place: each later edit is checked by `image.yml` on its pull request | |
| D10 | **Codex CLI reads the work before it is pushed,** in an environment of its own, with `.github` and `scripts` read only, as they stand on `step-10-checked-before-shown`. It is given the diff of those two folders alone as a file, ticked logic, by **Give a file…**, as the plan guide's second reader is | **Yes** | Codex CLI's reading of Session 8 found what T11 records. Read before the push, a fix costs no second run of the checks. A diff of `.github` and `scripts` alone holds no README and no plan, which are not classified logic | |
| D11 | **README:** *What is here* gains the two scripts; the drift section says each body is checked where it is made and again in `issues`; and the redactor's row says it takes AWS's error text too | **Yes** | It says what is so | |

## 5. What the agent does

**Claude Code**, in an environment on `rnv-color-mcp-aws` given whole and written, with the deployment record as a house document.

1. Reads `drift.yml`, `deploy.yml` and `pr.yml` at its clone's head. Where section 2 is not what it finds, it stops and says so.
2. Writes `scripts/check_issue_body.sh` and `scripts/test_check_issue_body.sh` (D1, D9). Then it changes `drift.yml` (D2, D4, D5, D7, D8), `deploy.yml` and `pr.yml` (D6, D7), adds the new test to `image.yml`, and edits the README (D11). Where a command's error text is redirected, the command's own exit code is still the one the step acts on, as Session 8 kept it.
3. Runs both test scripts and shows each new test can fail: with the ARN rule taken out of the check, its test fails; with a `leaks()` put back in `drift.yml`, the workflow test fails; with `2>` taken off `get-function`, the AWS CLI test fails. Runs `bash -n` on each script, and `actionlint` if its image holds it; where it does not, the agent says so.
4. Commits in its clone, one commit for each decision where they separate. A comment says what the code does, never a step or a decision by its number.
5. Never writes a real function URL, account number, ARN or bucket name anywhere, and changes nothing in `stack/`, `bootstrap/` or `app/`.

**Codex CLI**, after the work has landed on the branch, reads `.github` and `scripts`, and the diff of those two folders it is given as a file, and changes nothing (D10).

## Your part

### Y1: The build, in an environment

**Where:** the dashboard: Plan, Plans
**Needs:** nothing
**Confirmed by:** your tick

On the dashboard's **Plan** page, **Plans** tab, the row **rnv-color-mcp-aws-step-10-every-issue-body-checked-before-it**: press **Prepare…**. Tick **Claude Code** alone, and the house document `rnv-color-mcp-aws-deployment.md`. Its first message:

```text
Step 10 of rnv-color-mcp-aws, by this plan as approved. Read drift.yml, deploy.yml and pr.yml first, and stop if section 2 is not what you find. Then section 5, steps 2 to 5. Never write a real function URL, account number, ARN or bucket name anywhere.
```

Then, on the **Work** page, **Environments** tab, its row: press **Review plan**, then **Open**. When it has committed, **Close** it as proposed. Tell the Color MCP well's conversation, which reads its commits before you land them.

### Y2: The branch, and the landing

**Where:** the dashboard: Projects, Projects
**Needs:** Y1
**Confirmed by:** its work landed: 1

Do this once the well's conversation has said the work agrees. On the **Projects** page, **Projects** tab, the row **rnv-color-mcp-aws**: press **Open**. In its window, press **New branch…** and name it `step-10-checked-before-shown`. Then on the **Work** page, **Environments** tab, the closed environment's row from Y1: press **Land**.

### Y3: The diff for Codex CLI

**Where:** this PC
**Needs:** Y2
**Confirmed by:** your tick

With the project's clone on `step-10-checked-before-shown`, write the diff of `.github` and `scripts` alone, against `main`, to a file. Nothing else of the repository is in it.

```rnv-run
in: C:\RNV\Dev\software\ai-services\rnv-color-mcp-aws
git diff --output="$env:TEMP\step-10-github-and-scripts.diff" main...HEAD -- .github scripts
```

Then tick **Done**.

### Y4: Codex CLI reads it

**Where:** the dashboard: Plan, Plans
**Needs:** Y3
**Confirmed by:** your tick

On the **Plan** page, **Plans** tab, the same row as in Y1: press **Prepare…**. Tick **Codex CLI** alone, with `.github` and `scripts` read. Its first message:

```text
Read only. In .github/workflows and scripts, as they stand here, and in the diff you are given as a file: can an issue body reach a step's env:, a job output, a log or a summary before scripts/check_issue_body.sh has passed it? Can any AWS CLI call's error text, or anything AWS answers, reach a log or a summary without passing scripts/redact_plan.sh? Does any step act on the redactor's or the check's exit code where it should act on the AWS call's? Would scripts/test_check_issue_body.sh fail if the ARN rule were taken out of the check? Answer each finding by file and line. Change nothing.
```

On the **Work** page, **Environments** tab, its row: press **Review plan**, then **Open**, then **Agents**. In the Agents window, press **Give a file…**, give it the file Y3 wrote, `step-10-github-and-scripts.diff` in your temporary folder, ticked **logic**. **Close** it when it has answered. If it found nothing, tick **Done** with *nothing found*. If it found something, paste it to the Color MCP well's conversation, which says whether it needs a fix. A fix is an environment as in Y1, with the findings as its first message, prepared while the clone is still on `step-10-checked-before-shown`. When it closes, press only **Land** on its row, on the **Work** page, **Environments** tab: no second **New branch…**. Then tick **Done**.

### Y5: Push it, and open the pull request

**Where:** the dashboard: System, Backups
**Needs:** Y4
**Confirmed by:** your tick

On the **System** page, **Backups** tab: press **Back up now**, with **Push to repos** ticked. Then on the **Projects** page, **Projects** tab, the row **rnv-color-mcp-aws**: press **Open**, then **Open pull request…**, titled `Step 10: every issue body checked before it is shown, and every AWS error redacted`. When its checks have finished, do L230, then tick **Done**.

### Y6: Merge it

**Where:** the dashboard: Projects, Projects
**Needs:** Y5
**Confirmed by:** your tick

On the **Projects** page, **Projects** tab, the row **rnv-color-mcp-aws**: press **Open**. On the pull request's row, press **Merge…**, then **Remove the branch…**. Then on the **System** page, **Backups** tab: press **Bring in…** for **rnv-color-mcp-aws**.

### Y7: The deploy run, and one drift run

**Where:** [rnv-color-mcp-aws's drift workflow](https://github.com/RNVizion/rnv-color-mcp-aws/actions/workflows/drift.yml)
**Needs:** Y6
**Confirmed by:** your tick

On that page press **Run workflow**, set **Use workflow from** to `main`, then press the green **Run workflow**. While it runs, open **deploy** in the list on the left and its newest run, the merge's. It must be green, with the digest *already in ECR, not pushed*, `probe: 11 passed, 0 failed` for the function URL, and a second plan of *No changes*. Then the drift run: it must be green, and its **The warnings** table must show `scan findings` kept open on #14, with no *its body withheld*. Paste both summaries to the Color MCP well's conversation, then tick **Done**.

### Y8: The deployment record, and the things to do

**Where:** the dashboard: Wells, Wells
**Needs:** Y7
**Confirmed by:** your tick

On the **Wells** page, the card **Color MCP**, its **Documents** tab: press **Revise…** on `rnv-color-mcp-aws-deployment.md` with the text of its rev 9, which the well's conversation drafts from Y7's summaries. Then on the **Today** page, **Waiting on you** panel, tick **Done** on T11, T12 and T13, each with the pull request's number as its note.

## Looks

### L230: Nothing withheld, nothing raw

**From:** Y5, D2, D6 and D7
**Answered by:** Y5

On the pull request: the `image` log shows both scripts' tests passed. The `pr / plan` log and summary, searched for `lambda-url` and `arn:aws`, find no address and no ARN.

## 6. Order of work, once approved

1. **Y1**, then the well's conversation reads the commits, then **Y2**.
2. **Y3**, **Y4**, and any fix.
3. **Y5**, with **L230**.
4. **Y6**, **Y7**, **Y8**.

## Approval

```
Name: Christian Smith
Date: 12/20/2026
Changed: None
```

```rnv-sheet
{
  "project": "rnv-color-mcp-aws",
  "task": "step-10-checked-before-shown",
  "agents": [
    {
      "agent": "claude-code",
      "share": 85,
      "mounts": [
        {
          "repo": "C:\\RNV\\Dev\\software\\ai-services\\rnv-color-mcp-aws",
          "path": ".",
          "mode": "write",
          "why": "the check and its tests in scripts, the four workflows, and the README"
        }
      ]
    },
    {
      "agent": "codex-cli",
      "share": 15,
      "mounts": [
        {
          "repo": "C:\\RNV\\Dev\\software\\ai-services\\rnv-color-mcp-aws",
          "path": ".github",
          "mode": "read",
          "why": "D10: the workflows that make, check and print issue bodies and AWS's answers"
        },
        {
          "repo": "C:\\RNV\\Dev\\software\\ai-services\\rnv-color-mcp-aws",
          "path": "scripts",
          "mode": "read",
          "why": "D10: the check, the redactor and their tests"
        }
      ]
    }
  ]
}
```
