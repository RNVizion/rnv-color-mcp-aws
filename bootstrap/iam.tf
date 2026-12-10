# GitHub's OIDC provider and the three roles (decision 9, D4, D5).
#
# Neither CI role can change IAM, nor anything made in this configuration: those
# change only by hand, in CloudShell.

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
  # No thumbprint_list: for GitHub, IAM validates against its own trusted CAs and
  # ignores any thumbprint (the provider's documentation, 6.74.0).
}

# GitHub's changelog of 23 April 2026: repositories created on or after 15 July
# 2026 get immutable subject claims, which name the owner and the repository by
# id as well as by name ("repo:<owner>@<owner id>/<repo>@<repo id>:..."). A
# repository deleted and remade under the same name gets a new id, so it cannot
# match these subjects.
locals {
  github_owner_id      = "18348535"
  github_repository_id = "1475100954"

  github_subject_repo = "repo:RNVizion@${local.github_owner_id}/rnv-color-mcp-aws@${local.github_repository_id}"

  # Session 7's D3: the one workflow on main the plan role trusts, as GitHub
  # names it in the token's job_workflow_ref claim ("<owner>/<repo>/<path>@<ref>").
  drift_workflow_ref = "${local.github_repository}/.github/workflows/drift.yml@refs/heads/main"
}

# Trust: GitHub's token, for the audience sts.amazonaws.com, for two subjects:
# this repository's pull requests, and drift.yml alone on main (Session 7, D3).
data "aws_iam_policy_document" "trust_plan" {
  statement {
    sid     = "PullRequests"
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    # This repository's pull requests, and nothing else.
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["${local.github_subject_repo}:pull_request"]
    }
  }

  # Session 7's D3: the weekly warnings, drift.yml, on main, and no other
  # workflow there. A job on main that names no environment is given the
  # subject "...:ref:refs/heads/main" whatever its workflow, so the subject
  # alone would admit every workflow on main; job_workflow_ref names the file
  # the job is defined in, so the two together admit drift.yml's jobs alone.
  # IAM takes job_workflow_ref as a trust-policy condition key for GitHub's
  # tokens (the IAM User Guide, "Available keys for AWS OIDC federation",
  # GitHub's tab, read 10 December 2026). The subject, in its immutable form,
  # binds the repository by id; the workflow's path binds the file. drift.yml
  # takes no workflow_call, so no other workflow can run its jobs as its own.
  # deploy.yml's job names the environment deploy, so its subject is not this
  # one. The repository's OIDC subject is never customized: that would change
  # deploy's and pr's subjects too.
  statement {
    sid     = "DriftOnMain"
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["${local.github_subject_repo}:ref:refs/heads/main"]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:job_workflow_ref"
      values   = [local.drift_workflow_ref]
    }
  }
}

data "aws_iam_policy_document" "trust_deploy" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    # This repository's GitHub Environment `deploy`, and nothing else
    # (Session 6, Amendment A, A2). deploy.yml's job names it, and a job that
    # names an environment is given the subject "...:environment:<name>" in
    # place of its ref. The environment allows deployments from main alone,
    # so GitHub refuses a job of any other branch that names it; it also holds
    # RNV_AUTH_SIGNING_KEY (A1).
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["${local.github_subject_repo}:environment:deploy"]
    }
  }
}

data "aws_iam_policy_document" "trust_function" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account]
    }
  }
}

# ---------------------------------------------------------------------------
# The plan role: reads, and writes nothing (D4). It reads what a plan of
# bootstrap and of Session 3's stack refreshes, by name, and the state's objects,
# and (Session 7) the scan findings of ECR's images. It holds no lock, so the
# plan job and drift.yml run with -lock=false.

data "aws_iam_policy_document" "plan" {
  # s3:ListBucket is left without an s3:prefix condition. The S3 backend's
  # documentation (read 1 December 2026) does not name the prefixes it lists, and
  # a condition allowing only the state keys and their .tflock files may deny a
  # list the backend makes on every init and plan (believed to be "env:/", the
  # default workspace_key_prefix; not read from its source). It is held to the
  # state bucket, and shows key names only: reading a state needs s3:GetObject on
  # its key, granted below for the keys this role uses alone.
  statement {
    sid       = "StateList"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.state.arn]
  }

  statement {
    sid     = "StateRead"
    actions = ["s3:GetObject"]
    resources = [
      "${aws_s3_bucket.state.arn}/${local.bootstrap_state_key}",
      "${aws_s3_bucket.state.arn}/${local.stack_state_key}",
    ]
  }

  # Bootstrap's own resources, refreshed.
  #
  # s3:GetBucket* can be no narrower in what it reaches: its resource is the state
  # bucket's ARN alone, and every action it matches reads a setting of that bucket
  # (policy, ACL, versioning, tags and the rest a refresh of aws_s3_bucket reads),
  # never an object, which only s3:GetObject on "<bucket>/<key>" reads.
  statement {
    sid = "BucketRead"
    actions = [
      "s3:GetBucket*",
      "s3:GetAccelerateConfiguration",
      "s3:GetEncryptionConfiguration",
      "s3:GetLifecycleConfiguration",
      "s3:GetReplicationConfiguration",
    ]
    resources = [aws_s3_bucket.state.arn]
  }

  statement {
    sid       = "OidcProviderRead"
    actions   = ["iam:GetOpenIDConnectProvider"]
    resources = [aws_iam_openid_connect_provider.github.arn]
  }

  statement {
    sid = "RolesRead"
    actions = [
      "iam:GetRole",
      "iam:GetRolePolicy",
      "iam:ListAttachedRolePolicies",
      "iam:ListRolePolicies",
    ]
    resources = [local.plan_role_arn, local.deploy_role_arn, local.fn_role_arn]
  }

  statement {
    sid = "RepositoryRead"
    actions = [
      "ecr:DescribeImages",
      "ecr:DescribeRepositories",
      "ecr:GetLifecyclePolicy",
      "ecr:GetRepositoryPolicy",
      "ecr:ListTagsForResource",
    ]
    resources = [aws_ecr_repository.app.arn]
  }

  # Session 7's D3: ECR's scan findings, read by drift.yml's findings job for
  # the digest the function runs. Reads; the scan itself is ECR's, on push.
  statement {
    sid       = "ScanFindingsRead"
    actions   = ["ecr:DescribeImageScanFindings"]
    resources = [aws_ecr_repository.app.arn]
  }

  # Session 3's stack, refreshed: the function, its URL and permissions, its log group.
  statement {
    sid = "FunctionRead"
    actions = [
      "lambda:GetFunction",
      "lambda:GetFunctionCodeSigningConfig",
      "lambda:GetFunctionConcurrency",
      "lambda:GetFunctionConfiguration",
      "lambda:GetFunctionRecursionConfig",
      "lambda:GetFunctionUrlConfig",
      "lambda:GetPolicy",
      "lambda:GetRuntimeManagementConfig",
      "lambda:ListTags",
      "lambda:ListVersionsByFunction",
    ]
    resources = [local.function_arn]
  }

  # logs:DescribeLogGroups cannot be limited to one log group: the Service
  # Authorization Reference for CloudWatch Logs (list_logs.html, read 1 December
  # 2026) lists no resource type for it, where DescribeLogStreams lists log-group.
  # It is held to this account and region, and lists log groups' settings, never
  # their events.
  statement {
    sid       = "LogGroupList"
    actions   = ["logs:DescribeLogGroups"]
    resources = ["arn:${local.partition}:logs:${local.region}:${local.account}:log-group:*"]
  }

  statement {
    sid       = "LogGroupRead"
    actions   = ["logs:ListTagsForResource", "logs:ListTagsLogGroup"]
    resources = [local.log_group_arn, "${local.log_group_arn}:*"]
  }
}

resource "aws_iam_role" "plan" {
  name               = local.plan_role_name
  description        = "Read-only terraform plan for pull requests, and drift.yml on main, of ${local.github_repository}"
  assume_role_policy = data.aws_iam_policy_document.trust_plan.json
}

resource "aws_iam_role_policy" "plan" {
  name   = "plan-read-only"
  role   = aws_iam_role.plan.id
  policy = data.aws_iam_policy_document.plan.json
}

# ---------------------------------------------------------------------------
# The deploy role: only what Session 3's stack does (D4). The function, its URL
# and permissions, its log group; a push to the repository; PassRole on the
# function's role alone; the stack's state with its lock. No IAM change, and
# nothing bootstrap made can be changed.

data "aws_iam_policy_document" "deploy" {
  # s3:ListBucket is left without an s3:prefix condition. The S3 backend's
  # documentation (read 1 December 2026) does not name the prefixes it lists, and
  # a condition allowing only the state keys and their .tflock files may deny a
  # list the backend makes on every init and plan (believed to be "env:/", the
  # default workspace_key_prefix; not read from its source). It is held to the
  # state bucket, and shows key names only: reading a state needs s3:GetObject on
  # its key, granted below for the keys this role uses alone.
  statement {
    sid       = "StateList"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.state.arn]
  }

  statement {
    sid       = "StackStateReadWrite"
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${aws_s3_bucket.state.arn}/${local.stack_state_key}"]
  }

  statement {
    sid       = "StackStateLock"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.state.arn}/${local.stack_state_key}.tflock"]
  }

  statement {
    sid = "Function"
    actions = [
      "lambda:AddPermission",
      "lambda:CreateFunction",
      "lambda:CreateFunctionUrlConfig",
      "lambda:DeleteFunction",
      "lambda:DeleteFunctionConcurrency",
      "lambda:DeleteFunctionUrlConfig",
      "lambda:GetFunction",
      "lambda:GetFunctionCodeSigningConfig",
      "lambda:GetFunctionConcurrency",
      "lambda:GetFunctionConfiguration",
      "lambda:GetFunctionRecursionConfig",
      "lambda:GetFunctionUrlConfig",
      "lambda:GetPolicy",
      "lambda:GetRuntimeManagementConfig",
      "lambda:ListTags",
      "lambda:ListVersionsByFunction",
      "lambda:PutFunctionConcurrency",
      "lambda:RemovePermission",
      "lambda:TagResource",
      "lambda:UntagResource",
      "lambda:UpdateFunctionCode",
      "lambda:UpdateFunctionConfiguration",
      "lambda:UpdateFunctionUrlConfig",
    ]
    resources = [local.function_arn]
  }

  # logs:DescribeLogGroups cannot be limited to one log group: the Service
  # Authorization Reference for CloudWatch Logs (list_logs.html, read 1 December
  # 2026) lists no resource type for it, where DescribeLogStreams lists log-group.
  # It is held to this account and region, and lists log groups' settings, never
  # their events.
  statement {
    sid       = "LogGroupList"
    actions   = ["logs:DescribeLogGroups"]
    resources = ["arn:${local.partition}:logs:${local.region}:${local.account}:log-group:*"]
  }

  statement {
    sid = "LogGroup"
    actions = [
      "logs:CreateLogGroup",
      "logs:DeleteLogGroup",
      "logs:DeleteRetentionPolicy",
      "logs:ListTagsForResource",
      "logs:ListTagsLogGroup",
      "logs:PutRetentionPolicy",
      "logs:TagResource",
      "logs:UntagResource",
    ]
    resources = [local.log_group_arn, "${local.log_group_arn}:*"]
  }

  # GetAuthorizationToken has no resource of its own; it gives a registry login,
  # and what that login may do is the statement below.
  statement {
    sid       = "RegistryLogin"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    sid = "ImagePush"
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:BatchGetImage",
      "ecr:CompleteLayerUpload",
      "ecr:DescribeImages",
      "ecr:DescribeRepositories",
      "ecr:GetDownloadUrlForLayer",
      "ecr:InitiateLayerUpload",
      "ecr:PutImage",
      "ecr:UploadLayerPart",
    ]
    resources = [aws_ecr_repository.app.arn]
  }

  statement {
    sid       = "FunctionRoleRead"
    actions   = ["iam:GetRole"]
    resources = [local.fn_role_arn]
  }

  statement {
    sid       = "FunctionRolePass"
    actions   = ["iam:PassRole"]
    resources = [local.fn_role_arn]

    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "deploy" {
  name               = local.deploy_role_name
  description        = "Deploy of the stack from main of ${local.github_repository}"
  assume_role_policy = data.aws_iam_policy_document.trust_deploy.json
}

resource "aws_iam_role_policy" "deploy" {
  name   = "deploy-stack"
  role   = aws_iam_role.deploy.id
  policy = data.aws_iam_policy_document.deploy.json
}

# ---------------------------------------------------------------------------
# The function's execution role (D5): writes its own log group, nothing else.
# Made here so the stack passes a role and never makes one.

data "aws_iam_policy_document" "function" {
  statement {
    sid       = "OwnLogGroup"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${local.log_group_arn}:*"]
  }
}

resource "aws_iam_role" "function" {
  name               = local.function_role_name
  description        = "Execution role of the Lambda function ${local.function_name}"
  assume_role_policy = data.aws_iam_policy_document.trust_function.json
}

resource "aws_iam_role_policy" "function" {
  name   = "own-log-group"
  role   = aws_iam_role.function.id
  policy = data.aws_iam_policy_document.function.json
}
