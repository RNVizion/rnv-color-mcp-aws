# Plan: rnv-color-mcp-aws step 11, the base image moved to python:3.13-slim's rebuild

**Status:** drafted 20 December 2026 in the Color MCP well's conversation, on Chris's words of that day (*you can plan it now*, the thing to do T9, after the drift run showed `base behind`); approved only by its Approval block.
**Built from:** `rnv-color-mcp-aws@c336276`: `app/Dockerfile`, `app/PIN`, `scripts/image_tag.sh`, `.github/workflows/image.yml`, `deploy.yml` and `drift.yml`'s `currency` job, and the README's rows for `app/Dockerfile` and `base behind` · step 10's diff, as its environment `step-10-checked-before-shown-a` made it, which changes none of the three lines below · the drift run on `main` after step 10's merge, its summaries as Chris pasted them on 20 December · the thing to do T9, in `rnv-vault@ca7e840` · the deployment record rev 8 (`_directorate@f955c09`).

## 1. What it delivers

One pull request on `RNVizion/rnv-color-mcp-aws`, from the branch `step-11-base-moved`, which answers T9:

1. **The base image moves to the index `python:3.13-slim` names today**, read by hand from Docker Hub, in the three places that name it together: `FROM` in `app/Dockerfile`, and `PROBE_RUNNER` in `.github/workflows/image.yml` and `.github/workflows/deploy.yml`.

The merge builds a new image at the same pin, probes it, pushes it under a new tag and deploys it by its digest. A caller sees the same tools and the same answers, and the image check proves that before anything reaches AWS. ECR's scan of the new image then says what Debian's rebuild cleared from issue #14.

## 2. Measured first

Read 20 December:

- **The drift run on `main` after step 10's merge** says `base behind`: `python:3.13-slim` names `sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534` today, and `app/Dockerfile` pins `sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7`. That value is the run's, which `currency` reads from `registry-1.docker.io`; it is not taken from there (D2).
- **The old digest is named in three places, and only there:** `app/Dockerfile` line 20 (`FROM`), `.github/workflows/image.yml` line 37 and `.github/workflows/deploy.yml` line 62 (`PROBE_RUNNER`). The README names the tag, not the digest. Step 10 changed none of these three lines.
- **The image's tag** is the pin's first twelve, then the first twelve of the SHA-256 of `app/Dockerfile`'s bytes (`scripts/image_tag.sh`). Today it is `b07f75bc4262-1e5193abbe88`. With the one digest changed in `FROM` and nothing else, it becomes **`b07f75bc4262-e0177f87cc43`**. So the merge's deploy run pushes a new image, and `pr / plan` plans the stack against the image deployed now, as at Session 9.
- **Issue #14, `scan findings`,** counts 38 on the digest deployed (2 critical, 17 high), all read on 17 December as the base's Debian packages (the deployment record rev 8). The tag had not moved from 4 December until this run.
- **#18's first `image` run** failed at *Build the image* when `public.ecr.aws` refused the adapter's pull with `429 Too Many Requests`, a limit on pulls without signing in, counted per address and shared by GitHub's runners.

**Not measured:** the index Docker Hub names when Chris reads it (Y1); what ECR's scan of the new image will find.

## 3. What it changes in the rules

None.

## 4. Decisions

| # | Decision | Recommended | Why | Chris |
|---|---|---|---|---|
| D1 | **The base moves to `sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534`**, in `FROM` and both `PROBE_RUNNER` lines in one commit, and nothing else in those files changes | **Yes** | The probe's runner is the same index as the base, so the three move together or the probe runs on another base than the image | |
| D2 | **Chris reads the index digest himself, from Docker Hub's tags API on this PC** (Y1), before the build. The run's value is only what his reading is compared to; where they differ, the build waits and the plan is revised | **Yes** | T9 and the README say the digest is read by hand, never from a run: a run's output is not a source for what the image is built on | |
| D3 | **No second reader.** The `image` check on the pull request is the gate: it builds the image on the new base, runs it as Lambda would and probes it, auth off and on, before any apply | **Yes** | Three lines that name one digest, as Session 9's pin was one line; what they could break, the check runs | |
| D4 | **No `apt-get upgrade` in `app/Dockerfile`** | **Yes** | One tag is one image: an upgrade would build a different image from the same files on another day, and `drift.yml` could no longer say how old the base is | |
| D5 | **The scan is read after the deploy, and nothing is promised of it.** T9 is ticked when #14 is closed, or lists only what Debian has not fixed, with a note of which | **Yes** | The rebuild's fixes are Debian's; which of the 38 they clear is known only from ECR's scan of the new image | |
| D6 | **The README is not changed** | **Yes** | It names the tag, not the digest, and its `base behind` row already says how the base moves | |
| D7 | **Where `public.ecr.aws` refuses the adapter's pull** (429), the failed job is re-run; the pull is not changed here | **Yes** | A shared runner's limit, not this change; a way to pull it that does not share one is a change of its own | |

## 5. What the agent does

**Claude Code**, in an environment on `rnv-color-mcp-aws`, with `app` and `.github` written and `scripts` read, and the deployment record as a house document.

1. Reads `app/Dockerfile` line 20, `.github/workflows/image.yml` line 37 and `.github/workflows/deploy.yml` line 62. Where any of them does not name `sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7`, or the old digest is named anywhere else, it stops and says so.
2. In each of the three, replaces that digest with `sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534`, and nothing else: the tag `python:3.13-slim@` and every comment stay as they are.
3. Shows that the old digest is named nowhere in the repository and the new one in those three lines alone. Runs `bash scripts/image_tag.sh .` and says what it printed: `b07f75bc4262-e0177f87cc43`. Where it prints another, it stops and says so.
4. Commits, one commit. It changes nothing else, adds no `apt-get` line, and never writes a real function URL, account number, ARN or bucket name anywhere.

## Your part

### Y1: The base's digest, read by hand

**Where:** this PC
**Needs:** nothing
**Confirmed by:** your tick

Read the index digest that Docker Hub names for `python:3.13-slim` today, and when it was pushed:

```rnv-run
in: C:\RNV\Dev\software\ai-services\rnv-color-mcp-aws
$t = Invoke-RestMethod https://hub.docker.com/v2/repositories/library/python/tags/3.13-slim; $t.digest; $t.last_updated
```

Its first line must be `sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534`. If it is, tick **Done**. If it is another, the tag has moved again since the drift run: stop, and paste both lines to the Color MCP well's conversation, which revises this plan.

### Y2: The build, in an environment

**Where:** the dashboard: Plan, Plans
**Needs:** Y1
**Confirmed by:** your tick

On the dashboard's **Plan** page, **Plans** tab, this plan's row: press **Prepare…**. Tick **Claude Code** alone, and the house document `rnv-color-mcp-aws-deployment.md`. Its first message:

```text
Step 11 of rnv-color-mcp-aws, by this plan as approved. Read the three lines of section 5, step 1, first, and stop if they are not what it says. Then section 5, steps 2 to 4: one commit. Never write a real function URL, account number, ARN or bucket name anywhere.
```

Then, on the **Work** page, **Environments** tab, its row: press **Review plan**, then **Open**. When it has committed, **Close** it as proposed. Tell the Color MCP well's conversation, which reads its commit before you land it.

### Y3: The branch, and the landing

**Where:** the dashboard: Projects, Projects
**Needs:** Y2
**Confirmed by:** its work landed: 1

Do this once the well's conversation has said the work agrees. On the **Projects** page, **Projects** tab, the row **rnv-color-mcp-aws**: press **Open**. In its window, press **New branch…** and name it `step-11-base-moved`. Then on the **Work** page, **Environments** tab, the closed environment's row from Y2: press **Land**.

### Y4: Push it, and open the pull request

**Where:** the dashboard: System, Backups
**Needs:** Y3
**Confirmed by:** your tick

On the **System** page, **Backups** tab: press **Back up now**, with **Push to repos** ticked. Then on the **Projects** page, **Projects** tab, the row **rnv-color-mcp-aws**: press **Open**, then **Open pull request…**, titled `Step 11: the base image moved to python:3.13-slim's rebuild`, its body:

```text
Moves the base, python:3.13-slim, from sha256:168d3a5d… to sha256:608ead88…, the index Docker Hub names for the tag today, read by hand. FROM in app/Dockerfile and PROBE_RUNNER in image.yml and deploy.yml move together. Same pin; the image's tag becomes b07f75bc4262-e0177f87cc43. No apt-get upgrade. drift.yml's base behind is closed by its next run; issue #14 is read after the deploy.
```

If `image` fails at *Build the image* with `429 Too Many Requests` from `public.ecr.aws`, open that run and press **Re-run jobs**, then **Re-run failed jobs**. When its checks have finished, do L234's first half, then tick **Done**.

### Y5: Merge it

**Where:** the dashboard: Projects, Projects
**Needs:** Y4
**Confirmed by:** your tick

On the **Projects** page, **Projects** tab, the row **rnv-color-mcp-aws**: press **Open**. On the pull request's row, press **Merge…** once its checks agree, then **Remove the branch…**. Then on the **System** page, **Backups** tab: press **Bring in…** for **rnv-color-mcp-aws**.

### Y6: The deploy run, and one drift run

**Where:** [rnv-color-mcp-aws's deploy workflow](https://github.com/RNVizion/rnv-color-mcp-aws/actions/workflows/deploy.yml)
**Needs:** Y5
**Confirmed by:** your tick

Open the newest run, the merge's, and wait for it. It must be green, with the tag `b07f75bc4262-e0177f87cc43`, its digest *pushed by this run*, `probe: 11 passed, 0 failed` for the function URL, and a second plan of *No changes*. If it fails at *Build the image* with `429 Too Many Requests`, press **Re-run failed jobs**. Then, at least five minutes after it ends, so ECR's scan of the new image is done: on [the drift workflow's page](https://github.com/RNVizion/rnv-color-mcp-aws/actions/workflows/drift.yml) press **Run workflow**, set **Use workflow from** to `main`, then press the green **Run workflow**. If its `findings` job is red saying the scan is not complete, run it once more. Paste the deploy run's summary and the drift run's whole summary, *The warnings* table with it, to the Color MCP well's conversation, then tick **Done**.

### Y7: The deployment record, and T9

**Where:** the dashboard: Wells, Wells
**Needs:** Y6
**Confirmed by:** your tick

On the **Wells** page, the card **Color MCP**, its **Documents** tab: press **Revise…** on `rnv-color-mcp-aws-deployment.md` with the text of its next revision, which the well's conversation drafts from Y6's summaries: the new base, tag and digest, and what ECR's scan then counts. Then on the **Today** page, **Waiting on you** panel, tick **Done** on T9 where #14 is closed or lists only what Debian has not fixed, with a note of which and the pull request's number.

## Looks

### L234: The base moved, seen at each gate

**From:** Y4, Y6, D1, D3 and D5
**Answered by:** Y4 and Y6

On the pull request: `image` green, and `pr / plan`'s stack planned against the image deployed now. On the merge's deploy run: `b07f75bc4262-e0177f87cc43`, *pushed by this run*, and 11 of 11.

## 6. Order of work, once approved

1. **Y1**, then **Y2**, then the well's conversation reads the commit, then **Y3**.
2. **Y4**, with **L234**'s first half.
3. **Y5**, **Y6**, with the rest of **L234**, then **Y7**.

## Approval

```
Name: Christian Smith
Date: 12/20/2026
Changed: None
```

```rnv-sheet
{
  "project": "rnv-color-mcp-aws",
  "task": "step-11-base-moved",
  "agents": [
    {
      "agent": "claude-code",
      "share": 100,
      "mounts": [
        {
          "repo": "C:\\RNV\\Dev\\software\\ai-services\\rnv-color-mcp-aws",
          "path": "app",
          "mode": "write",
          "why": "app/Dockerfile, whose FROM names the base by its index digest"
        },
        {
          "repo": "C:\\RNV\\Dev\\software\\ai-services\\rnv-color-mcp-aws",
          "path": ".github",
          "mode": "write",
          "why": "PROBE_RUNNER in image.yml and deploy.yml, the same index as the base"
        },
        {
          "repo": "C:\\RNV\\Dev\\software\\ai-services\\rnv-color-mcp-aws",
          "path": "scripts",
          "mode": "read",
          "why": "image_tag.sh, to print the new tag"
        }
      ]
    }
  ]
}
```

## Amendment A: the old digest searched for where the base is pinned, D4's why as it holds, the base's tag named plainly, and a second read of the digest

**Status:** drafted 21 December 2026, for Chris's approval. **Not approved** until he approves it in the window; nothing in it is built before then.

The check of this plan as kept (`check-rnv-color-mcp-aws-step-11-the-base-image-moved-to-pyth-a`, read at `rnv-color-mcp-aws@9467aaf`) found two things that do not hold. First, section 2 says the old digest is named in three places "and only there". Once kept under `docs/plans/`, this plan names both digests itself, so section 5's steps 1 and 3, which search the whole repository, would stop the agent on the plan's own text if its clone holds `docs/`. Second, D4's why says `drift.yml` could no longer say how old the base is. `drift.yml` never says that: its `base behind` only compares the digest pinned with the digest the tag names today. The check also found section 2's "the tag had not moved" ambiguous between the base's tag and the image's. And Chris asked for a second read of the digest by hand, by Docker itself, beside Y1's. This amendment changes what sections 2, 4 and 5 say, and what Y1 is ticked on. It adds no step, changes no step's text, and changes nothing the agent writes: the same three lines move to the same digest, and the tag is still `b07f75bc4262-e0177f87cc43`.

| # | Decision | Recommended | Why | Chris |
|---|---|---|---|---|
| A1 | **The old digest is named in three places in `app`, `.github` and `scripts`, and only there:** `app/Dockerfile` line 20, `.github/workflows/image.yml` line 37 and `.github/workflows/deploy.yml` line 62. Section 5's steps 1 and 3 search those three folders alone, not `docs/plans/`, where this plan names both digests. Step 1 stops where the old digest is named anywhere else in them; step 3 shows it named nowhere in them and the new one in those three lines alone | **Yes** | The check found the old digest in a fourth file, this plan, at `docs/plans/`. That is the plan's own text, not a place the base is pinned, and the agent's search should not stop on it | |
| A2 | **D4's why reads:** one tag is one image. The tag is made from `app/Dockerfile`'s bytes, so an `apt-get upgrade` would build a different image under the same tag on another day. And `drift.yml`'s `base behind` compares only the digest pinned with the digest the tag names today, so with an upgrade it would go on reading as before, while no longer matching the packages in the image. D4 itself, no `apt-get upgrade`, stands | **Yes** | Its first half holds (`scripts/image_tag.sh`). Its second half said `drift.yml` tells the base's age, which it never does | |
| A3 | **Section 2's line on issue #14 reads:** the base's tag, `python:3.13-slim`, had named the same index since it was read on 4 December, until the drift run after step 10's merge. The image's own tag moved on 17 December, with the pin | **Yes** | "The tag" could be read as either. The base's tag is meant | |
| A4 | **A second read by hand in Y1:** beside Y1's command, Chris runs `docker buildx imagetools inspect python:3.13-slim` in PowerShell on this PC, where Docker is there, and reads its `Digest:` line. Y1 is ticked **Done** only when every digest printed, the tags API's and Docker's, is `sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534`. Where any differs, he stops and pastes what each printed to the Color MCP well's conversation. Where Docker is not on this PC, the tags API's read alone stands, as Y1 says | **Yes** | The check could not confirm that the tags API's `digest` is the multi-platform index. Docker reads the index from the registry itself, the way the README and `drift.yml` name for a read by hand. Two reads that agree leave nothing to trust from a run | |

### Approval

```
Name: Christian Smith
Date: 12/21/2026
Changed: None
```
