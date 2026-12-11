# Plan: rnv-color-mcp-aws Session 8, every function URL masked in pr.yml, and README line 204

**Status:** drafted, 11 December 2026 (clock-read, 20:10 UTC / 15:10 EST), on Chris's words of 11 Dec: "lets make a plan to fix both of those items in one run". **Not approved** until Chris approves it in the window.

**Built from:** the color-mcp well's queue at rnv-vault@59d0f07 (items `pr-yml-mask-every-function-url` and `line-204-update`); the deployment record `wells/color-mcp/rnv-color-mcp-aws-deployment.md` at _directorate@28c93be2 (rev 5), its `pr.yml` and `drift.yml` rows and Sessions 5 to 7; the AI Engineering Practices at rnv-canon@3669ee0; Chris's reading of `drift.yml` at `a61f929` (lines 73 and 296), 11 Dec; Chris's word of 11 Dec that "D9 section E" is the README's run 3 entry, "3. A pin that cannot run", already in the README. **Not read for this plan:** rnv-color-mcp-aws itself. No line of `pr.yml`, `drift.yml` or the README has been seen here. Section 2 says what the agent reads before it writes.

**Answers:** `pr-yml-mask-every-function-url`

## 1. What it delivers

One pull request on `RNVizion/rnv-color-mcp-aws`, branch `session-8-mask`, carrying both of the well's open items for this project:

1. **`pr-yml-mask-every-function-url`** (urgent, opened 10 Dec by Chris). `pr.yml` masks only the URL id it reads from the stack's state (`auth_url`, Session 6's D2). If a plan replaced the function URL, the new URL wouldn't be in the state yet, so it wouldn't be masked and would be printed in the plan's summary and log of a public repository. `drift.yml` has masked every function URL by its hostname's shape, and printed the plan's log masked, since `9e89b11` (#13). Found at Session 7's #13; nothing leaked there.
2. **`line-204-update`** (normal, opened 9 Dec). The README at `cb871a1`, *How to read the deploy run*, its last line under the CloudShell command, says "The deployment's own record holds it". That's untrue: the deployment record (rev 4 on) and rnv-color-mcp's Credentials & Deployment both leave the URL out on purpose. CloudShell is the one place to read it.

What doesn't change: Terraform (`stack/`, `bootstrap/`), `deploy.yml`, the image, the pin, the auth secrets, and anything a caller of the URL sees. The deploy on the merge is expected to apply nothing.

## 2. What was measured first

**From the record (rev 5), not from the repository:**
- `pr.yml`'s `plan` job reads the function URL from the stack's state and masks it as `auth_url`. That's the only URL mask the record names for `pr.yml`.
- `drift.yml` masks every function URL by its hostname's shape and prints the plan's log masked (`9e89b11`). Its issue bodies hold structured fields only, and a body still naming a URL, an ARN, twelve lone digits or the bucket is withheld.
- `image.yml` tests the probe and the token script, so a home for script tests exists.
- `main` was at `a61f929` (#13's merge) at Session 7's close.
- **Measured by Chris, 11 Dec, in `drift.yml` at `a61f929`:** the `drift` and `findings` jobs run only on `main` (`if: github.ref == 'refs/heads/main'`, lines 73 and 296). On a branch only `currency` runs, so D1's change to `drift.yml` can be exercised only after the merge (Y4).

**For the agent to read first, at `main`'s head, and quote in its first report before writing anything:**
- `drift.yml`: the masking step or steps, the hostname pattern exactly as written, where it's applied (summary, log, issue bodies), and how the plan's log is printed masked.
- `pr.yml`: the `plan` job, where `auth_url` is read and masked, and every place Terraform's output reaches the job summary or the log.
- The README: the line saying "The deployment's own record holds it", found by its text, since its number may have moved from 204 after #13. Also any other README line saying which workflows mask the URL.
- Where script tests run today, and whether `drift.yml`'s masker already has a test.

If `drift.yml`'s masking isn't as the record says, the agent stops and tells Chris before going on.

## 3. What it changes in the rules

None.

## 4. Its decisions

| # | Decision | Recommended | Why | Chris |
|---|---|---|---|---|
| D1 | One masker, shared: `drift.yml`'s hostname-shape masking moves into `scripts/mask_urls.sh`, called by `pr.yml`'s `plan` job and by `drift.yml`; `drift.yml`'s output doesn't change | Yes. Fallback: copy the pattern into `pr.yml` with a comment naming `drift.yml` as its twin | Two copies are how this bug happened: `pr.yml` lagged `drift.yml`. Same rule as the runbook's principle 7, *one input, one parser* | |
| D2 | `pr.yml` masks every function URL by shape in the plan's summary and log, for `bootstrap` and `stack` both. The log is printed only through the masker. The existing mask of `auth_url` from state stays | Yes | The shape catches a URL no state holds yet. The mask read from state stays as a second layer | |
| D3 | The masker is tested with no AWS, on made-up text: a URL of `us-east-2`'s function-URL shape with an id that isn't real, the same inside a Terraform plan line, one with a path, and a near-miss that must stay as written. Output must hold no id. It runs where the probe and token-script tests run | Yes | It proves the mask for a URL the state doesn't hold, without touching the live URL. Replacing the real URL to test this is out: it changes the live endpoint and is the leak being closed | |
| D4 | README: the sentence becomes "The URL is written in no record: read it here, in CloudShell." Any README line saying which workflows mask the URL names `pr.yml` and `drift.yml` both, by shape | This wording | The record and Credentials & Deployment leave the URL out on purpose | |
| D5 | Scope is the two queue items alone. Out: the app/PIN parsers fix (done at Session 5's D3, `scripts/read_pin.sh`) and D9 section E (the README's run 3 entry, "3. A pin that cannot run", already in the README) | Yes | Neither has anything left to do | |
| D6 | Before the merge, an independent read by Codex CLI, read-only, of the pull request's diff in `.github` and `scripts` (the README is not its to read), as at Sessions 4 to 7 | Yes | Codex CLI's reading at #13 found the redaction gaps `9e89b11` closed. A second reader suits a change whose whole point is what's printed | |

## 5. What the agent does

1. Reads section 2's list at `main`'s head and reports what it read, quoted, with the commit. It stops if `drift.yml`'s masking isn't as the record says.
2. Creates branch `session-8-mask` from `main`.
3. D1: writes `scripts/mask_urls.sh` from `drift.yml`'s pattern unchanged, and points `drift.yml` at it.
4. D2: routes `pr.yml`'s `plan` job's summary and log through the script and keeps the `auth_url` mask.
5. D3: writes the test and wires it in beside the probe and token-script tests.
6. D4: edits the README.
7. Commits, one commit per decision where they separate cleanly, and opens the pull request against `main`, its body naming both queue item ids. It never writes a real function URL anywhere: not in a commit message, the body, the test or a comment.
8. Hands the diff to Codex CLI (D6) and reports its findings to Chris with what it changed for each.
9. Closes its report with what the well's conversation will need: the PR number, its head commit, Codex CLI's findings and what was done with each, and the masker's pattern as written. Once Chris has merged (Y3), run `drift.yml` on `main` (Y4) and read the deploy (Y5), the well's conversation drafts the deployment record rev 6 from these and puts both queue items to Chris to close as done.

The agent never: changes `stack/`, `bootstrap/`, `deploy.yml` or any secret; runs anything against AWS; merges.

## Your part

### Y1: The build, in an environment
**Where:** the dashboard: Plan, Plans
**Needs:** nothing
**Confirmed by:** your tick

On **Plan**, **Plans**, find the row for this plan and press **Prepare…**. Tick **Claude Code** and **Codex CLI**, as the sheet below says. Where Prepare offers house documents, tick the well's `rnv-color-mcp-aws-deployment.md` for Claude Code, since section 2 checks the repository against it. Then give it this first message:

```
Session 8 of rnv-color-mcp-aws, by this plan as approved. Start at section 2: read drift.yml's masking, pr.yml's plan job and the README's "The deployment's own record holds it" at main's head, and report them quoted, with the commit, before writing anything. Stop if drift.yml's masking is not as the record says. Then sections 4 and 5, on branch session-8-mask: one pull request into main, naming pr-yml-mask-every-function-url and line-204-update. Codex CLI reads its diff read-only (D6) before you report. Never write a real function URL anywhere. Do not merge.
```

Close the environment when its work is committed and proposed: the branch pushed and the pull request open.

### Y2: Look at the plan's log (L1)
**Where:** [GitHub, pull requests](https://github.com/RNVizion/rnv-color-mcp-aws/pulls)
**Needs:** Y1
**Confirmed by:** your tick

Open the Session 8 pull request, go to **Checks**, then **pr**, then **plan**, and do L1 below.

### Y3: Merge the pull request
**Where:** [GitHub, pull requests](https://github.com/RNVizion/rnv-color-mcp-aws/pulls)
**Needs:** Y2
**Confirmed by:** your tick

Only when every check is green and Codex CLI's findings are answered (D6): open the Session 8 pull request into `main`, press **Merge pull request**, then **Confirm merge**, then **Delete branch**.

### Y4: Run drift.yml once on main
**Where:** [GitHub Actions, drift.yml](https://github.com/RNVizion/rnv-color-mcp-aws/actions/workflows/drift.yml)
**Needs:** Y3
**Confirmed by:** your tick

Press **Run workflow** (right), set **Use workflow from** to `main`, and press the green **Run workflow**. When the run finishes, open it and read its summary: green, and every function URL masked. Its `drift` and `findings` jobs run on `main` alone, so this is the first run of D1's shared masker in `drift.yml`. It opens no issue unless the drift is real. If it does open one, read the issue before anything else.

### Y5: Read the deploy run on the merge
**Where:** [GitHub Actions, deploy.yml](https://github.com/RNVizion/rnv-color-mcp-aws/actions/workflows/deploy.yml)
**Needs:** Y3
**Confirmed by:** your tick

Open the top run, whose commit is the merge, and wait for it to finish. It should be green, with apply `0 added, 0 changed, 0 destroyed`, the function URL `probe: 11 passed, 0 failed`, and a second plan of *No changes*. Copy its summary and its run number (in the address, after `/runs/`).

### Y6: Bring the result to the well
**Where:** the dashboard: Wells, Wells
**Needs:** Y4, Y5
**Confirmed by:** your tick

Open the Color MCP well's conversation and paste in the deploy run's summary and number, the drift run's number and what it found, the merge commit and the PR number. From these it drafts the deployment record rev 6 and puts both queue items to you to close.

## Looks

### L1: The plan's log and summary name no URL
**From:** Session 8, D2
**Answered by:** pr / plan's job summary and step logs on the Session 8 pull request

The job summary and every step's log (expand each) show no `lambda-url` hostname and no URL id, only the mask (`***`). The plans of both `bootstrap` and `stack` are there.

## Approval

```
Name:
Date:
Changed:
```

```rnv-sheet
{
  "project": "rnv-color-mcp-aws",
  "task": "session-8-mask-every-url",
  "agents": [
    {
      "agent": "claude-code",
      "share": 85,
      "mounts": [
        {
          "repo": "C:\\RNV\\Dev\\software\\ai-services\\rnv-color-mcp-aws",
          "path": ".",
          "mode": "write",
          "why": "the branch session-8-mask: pr.yml, drift.yml, scripts/mask_urls.sh, its test, the README"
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
          "why": "D6: pr.yml and drift.yml in the pull request's diff"
        },
        {
          "repo": "C:\\RNV\\Dev\\software\\ai-services\\rnv-color-mcp-aws",
          "path": "scripts",
          "mode": "read",
          "why": "D6: mask_urls.sh and its test in the pull request's diff"
        }
      ]
    }
  ]
}
```
