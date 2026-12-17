# Plan: rnv-color-mcp-aws Session 8, every function URL redacted in every workflow's log and summary

**Status:** drafted 11 December 2026 in the Color MCP well's conversation, on Chris's words of that day (*lets make a plan to fix both of those items in one run*), and revised 17 December by the RNV Dashboard chat, which read the repository; approved only by its Approval block.
**Built from:** `rnv-color-mcp-aws@46ad4c4`, whose files outside `docs/plans` are `a61f929`'s, GitHub's `main`: `.github/workflows/pr.yml`, `drift.yml`, `deploy.yml` and `image.yml`, `scripts/` and `README.md`, each read whole or where it redacts · the deployment record rev 5 and the build plan rev 5 in `software\_directorate@28c93be` · the vault at `06d1be5`: the queue items `pr-yml-mask-every-function-url` and `line-204-update` · HashiCorp's bulletin HCSEC-2026-64 as updated 15 December, read 17 December.
**Answers:** `pr-yml-mask-every-function-url`

## 1. What it delivers

One pull request on `RNVizion/rnv-color-mcp-aws`, from the branch `session-8-mask`, closing both open items of this project:

1. **No workflow's log or summary can carry a function URL, whichever URL it is.** Today `drift.yml` redacts every function URL by its hostname's shape, and `pr.yml` and `deploy.yml` redact only the one the stack's state holds. One script redacts for all three.
2. **The README stops saying the deployment's record holds the URL.** It is written in no record.

Nothing a caller sees changes: `stack/`, `bootstrap/`, the image, the pin and the secrets are as they were. The deploy on the merge applies nothing.

## 2. Measured first

Read at `a61f929`, 17 December:

- **`drift.yml`, job `drift`,** holds a `redact` function in Perl that replaces four things: every Lambda function URL by its hostname's shape; the URL id from the state, standing alone; the state bucket's name; any twelve digits standing alone. Its log and its summary both get the redacted plan.
- **`pr.yml`, job `plan`,** prints `plan-$d.txt` to the log as it is, relying on GitHub's masks, which know only the id read from the state; its summary goes through a `sed` that knows the same id and no other.
- **`deploy.yml`** has three `redact` functions of its own, in *Apply the stack, by digest* (two) and *Plan again, which must show no changes* (one), with the same limit. `apply.txt` and `replan.txt` are printed to the log as they are.
- **Shown on made-up text, 17 December:** given a plan's line with a function URL whose id is not the state's, `drift.yml`'s function takes it out, and the `sed` of `pr.yml` and `deploy.yml` prints it whole. A URL replaced by hand in the console gives such a line.
- **One edge of `drift.yml`'s function:** with `TF_STATE_BUCKET` empty it leaves the bucket's name in and says nothing. Each job refuses an empty one before it today; a shared script must refuse for itself.
- **The README's sentence** is the last line of *How to read the deploy run*: *The deployment's own record holds it.* The record rev 5 says its address is written nowhere, and to read it in CloudShell.
- **Script tests** run in `image.yml`, as `bash aws/scripts/test_read_pin.sh` and `bash aws/scripts/test_mint_token.sh`, with no AWS.
- **HashiCorp's downloads still pass:** the workflows pin Terraform 1.17.2 by version, by HashiCorp's signature and by the zip's own SHA-256, and `drift.yml`'s scheduled run this week was green. HashiCorp says its signing keys were not found compromised. This plan bumps nothing of HashiCorp's.

**Not measured:** whether the agent's image holds `perl`, which the GitHub runner and Git Bash both do. The agent says if it does not.

## 3. What it changes in the rules

None.

## 4. Decisions

| # | Decision | Recommended | Why | Chris |
|---|---|---|---|---|
| D1 | **One redactor, `scripts/redact_plan.sh`:** `drift.yml`'s function moved whole, all four replacements as they are. It reads the text on standard input and `TF_STATE_BUCKET` and `URL_ID` from its environment, never as arguments. It exits with an error, printing none of the text, where `TF_STATE_BUCKET` is empty; `URL_ID` may be empty. `drift.yml` calls it, and what `drift.yml` prints does not change | **Yes** | Copies that drifted apart are how `pr.yml` came to lag `drift.yml` | |
| D2 | **`pr.yml`:** the plan's log and its summary, for `bootstrap` and `stack`, both go through the script. GitHub's masks stay, as a second layer | **Yes** | This is the urgent item: a pull request's log and summary are public | |
| D3 | **`deploy.yml` too:** its three functions go, and the apply's and the second plan's log and summary go through the script. What it refuses, and when, does not change | **Yes** | It has the same limit, and the first draft of this plan left it out. Left alone it would be the one workflow that can still print a URL the state does not hold. It runs only after a merge, so the script's tests come first and Y6 reads its run | |
| D4 | **Tests, `scripts/test_redact_plan.sh`,** run by `image.yml` beside the other script tests, with no AWS and made-up text alone: a URL the state does not hold; the state's own id alone; an ARN and an ECR host; the bucket; two near-misses left as written (a digest whose hex holds twelve digits, and a host that is not a function URL's); an empty `TF_STATE_BUCKET` refused with none of the text printed; and no workflow holding a redaction of its own | **Yes** | It proves the case the live service cannot show without changing its real address, and stops a fourth copy | |
| D5 | **README:** the sentence becomes *It is written in no record: CloudShell is the one place to read it.* The table *What is here* gains the two scripts, and the lines that say how each workflow redacts say what is now so | **Yes** | The queue's second item | |
| D6 | **Codex CLI reads the work before it is pushed,** in an environment of its own, `.github` and `scripts` read only, as they stand on `session-8-mask`. It is given no diff | **Yes** | Its reading at Session 7 found the two gaps `drift.yml` then closed. Read before the push, a fix costs no second run of the checks; a diff would carry the README and this plan, which are not classified logic | |

## 5. What the agent does

**Claude Code**, in an environment on `rnv-color-mcp-aws` given whole and written, with the deployment record as a house document.

1. Reads the three workflows at its clone's head, and stops and says so where section 2 is not what it finds.
2. Writes `scripts/redact_plan.sh` and `scripts/test_redact_plan.sh` (D1, D4), then points `drift.yml`, `pr.yml` and `deploy.yml` at the script (D1 to D3), adds the test to `image.yml`, and edits the README (D5). Where a command's output is piped through the script, the command's own exit code is still the one the step acts on.
3. Runs the new tests, and shows each can fail: with the hostname's rule taken out of the script, the first test fails; with a `redact()` put back in a workflow, the last one does. Runs `bash -n` on each script and `actionlint` if its image holds it, else says it did not.
4. Commits in its clone, one commit for each decision where they separate. A comment says what the code does, never a session or a decision by its number.
5. Never writes a real function URL anywhere, and changes nothing in `stack/`, `bootstrap/` or `app/`.

**Codex CLI**, after the work has landed on the branch, reads `.github` and `scripts` and changes nothing (D6).

## Your part

### Y1: The build, in an environment

**Where:** the dashboard: Plan, Plans
**Needs:** nothing
**Confirmed by:** your tick

On the dashboard's **Plan** page, **Plans** tab, the row **rnv-color-mcp-aws-session-8-every-function-url-masked-in-pr**: press **Prepare…**. Tick **Claude Code** alone, and the house document `rnv-color-mcp-aws-deployment.md`. Its first message:

```text
Session 8 of rnv-color-mcp-aws, by this plan as approved. Read pr.yml, drift.yml and deploy.yml first, and stop if section 2 is not what you find. Then section 5, steps 2 to 5. Never write a real function URL anywhere.
```

Then, on the **Work** page, **Environments** tab, its row: **Review plan**, **Open**, and, when it has committed, **Close** it as proposed. Tell the RNV Dashboard chat, which reads its commits before you land them.

### Y2: The branch, and the landing

**Where:** the dashboard: Projects, Projects
**Needs:** Y1
**Confirmed by:** its work landed: 1

Once the RNV Dashboard chat has said the work agrees. On the **Projects** page, **Projects** tab, the row **rnv-color-mcp-aws**, press **Open**; in its window press **New branch…** and name it `session-8-mask`. Then on the **Work** page, **Environments** tab, the closed Session 8 environment's row: press **Land**.

### Y3: Codex CLI reads it

**Where:** the dashboard: Plan, Plans
**Needs:** Y2
**Confirmed by:** your tick

On the **Plan** page, **Plans** tab, the same row as in Y1: press **Prepare…**. Tick **Codex CLI** alone, with `.github` and `scripts` read. Its first message:

```text
Read only. In .github/workflows and scripts, as they stand here: can a Lambda function URL, its id, an ARN, the account's number or the state bucket's name still reach a job's log, a summary or an issue's body without passing scripts/redact_plan.sh or a check that withholds it? Does any step act on the redactor's exit code where it should act on terraform's? Would scripts/test_redact_plan.sh fail if the hostname's rule were taken out? Answer each finding by file and line. Change nothing.
```

Review it, **Open** it, and **Close** it when it has answered. If it found nothing, tick **Done** with *nothing found*. If it found something, paste it to the RNV Dashboard chat, which says whether it needs a fix; a fix is an environment as in Y1, its first message the findings, landed on `session-8-mask` as in Y2. Then tick **Done**.

### Y4: Push it, and open the pull request

**Where:** the dashboard: System, Backups
**Needs:** Y3
**Confirmed by:** your tick

On the **System** page, **Backups** tab: press **Back up now**, with **Push to repos** ticked. Then on the **Projects** page, the row **rnv-color-mcp-aws**, **Open**: press **Open pull request…**, titled `Session 8: every function URL redacted`. When its checks have finished, do L188, then tick **Done**.

### Y5: Merge it

**Where:** the dashboard: Projects, Projects
**Needs:** Y4
**Confirmed by:** your tick

On the **Projects** page, the row **rnv-color-mcp-aws**, **Open**, the pull request's row: press **Merge…**, then **Remove the branch…**. Then on the **System** page, **Backups** tab, press **Bring in…** for **rnv-color-mcp-aws**.

### Y6: The deploy run, and one drift run

**Where:** [rnv-color-mcp-aws's drift workflow](https://github.com/RNVizion/rnv-color-mcp-aws/actions/workflows/drift.yml)
**Needs:** Y5
**Confirmed by:** your tick

On that page press **Run workflow**, **Use workflow from** `main`, then the green **Run workflow**. While it runs, open **deploy** in the list on the left and its newest run, the merge's: it must be green, with *applied*, `probe: 11 passed, 0 failed` for the function URL, and a second plan of *No changes*. Then the drift run: green. Paste both summaries to the RNV Dashboard chat, then tick **Done**.

### Y7: The deployment record, and the queue

**Where:** the dashboard: Wells, Wells
**Needs:** Y6
**Confirmed by:** your tick

On the **Wells** page, the card **Color MCP**, its **Documents** tab: press **Revise…** on `rnv-color-mcp-aws-deployment.md` with the text of its rev 6, which the RNV Dashboard chat or the well's conversation drafts from Y6's summaries. Then on the **Work** page, **Queue** tab, close both items as done: *pr.yml: mask every function URL*, and *README line 204*.

## Looks

### L188: Nothing of the address in public

**From:** Session 8, D2 to D4
**Answered by:** Y4

On the pull request: `image`'s log shows the redactor's tests all passed; `pr / plan`'s summary and log hold both plans, and searching each for `lambda-url` finds no address.

## 6. Order of work, once approved

1. **Y1**, then the RNV Dashboard chat's reading, then **Y2**.
2. **Y3**, and any fix.
3. **Y4**, with **L188**.
4. **Y5**, **Y6**, **Y7**.

## Approval

```
Name: Christian Smith
Date: 12/17/2026
Changed: None
```

```rnv-sheet
{
  "project": "rnv-color-mcp-aws",
  "task": "session-8-redact-every-url",
  "agents": [
    {
      "agent": "claude-code",
      "share": 85,
      "mounts": [
        {
          "repo": "C:\\RNV\\Dev\\software\\ai-services\\rnv-color-mcp-aws",
          "path": ".",
          "mode": "write",
          "why": "the redactor and its tests in scripts, the four workflows, and the README"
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
          "why": "D6: the workflows that print a plan or an apply"
        },
        {
          "repo": "C:\\RNV\\Dev\\software\\ai-services\\rnv-color-mcp-aws",
          "path": "scripts",
          "mode": "read",
          "why": "D6: the redactor and its tests"
        }
      ]
    }
  ]
}
```
