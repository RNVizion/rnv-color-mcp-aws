# What the stack makes, in us-east-2 (D1): the function from the ECR image by
# digest, with the server's own auth on (Session 6), its function URL with no
# auth at AWS's level, the two permissions a new function URL needs, and its
# log group. Everything else it uses was made by bootstrap and is
# read here by name, never made: the ECR repository and the function's role.
#
# The deploy role may do exactly this and no more (bootstrap/iam.tf, "deploy").

data "aws_caller_identity" "current" {}

data "aws_region" "current" {}

locals {
  # The account's number is read from AWS, never written (decision 14).
  account = data.aws_caller_identity.current.account_id
  region  = data.aws_region.current.region

  # The names bootstrap/main.tf limits the deploy role to.
  name           = "rnv-color-mcp-aws"
  function_name  = "rnv-color-mcp-aws"
  log_group_name = "/aws/lambda/rnv-color-mcp-aws"
  function_role  = "rnv-color-mcp-aws-fn"

  repository_url = "${local.account}.dkr.ecr.${local.region}.amazonaws.com/${local.name}"

  by_digest = startswith(var.image, "sha256:")

  # By digest whenever there is one (decision 13). The tag form is only ever
  # planned, never applied: deploy.yml refuses to apply anything but a digest.
  image_uri = (local.by_digest
    ? "${local.repository_url}@${data.aws_ecr_image.app[0].image_digest}"
    : "${local.repository_url}:${var.image}"
  )

  # Decision 17's environment. The image sets the first five; they are set here
  # too so the function's configuration says what it runs with.
  # AWS_LWA_INVOKE_MODE is left unset: the adapter's default is buffered. No
  # HF_TOKEN, ever (decision 6).
  #
  # Session 6's D1: the server's own auth, on. These are rnv-color-mcp's own
  # variables (server.py, _build_auth), nothing new in it: a token must be
  # signed by Chris's key (D3), for this function's URL. RNV_AUTH_ISSUER is
  # left at the server's default, https://rnvizion.dev. The function URL stays
  # public at AWS's level (NONE, below): the server refuses, not AWS.
  environment = {
    FASTMCP_STATELESS_HTTP       = "true"
    FASTMCP_JSON_RESPONSE        = "true"
    RNV_PALETTE_STORE            = "/tmp/palettes.json"
    PORT                         = "7860"
    AWS_LWA_READINESS_CHECK_PATH = "/.well-known/glama.json"
    RNV_AUTH                     = "1"
    RNV_AUTH_PUBLIC_KEY          = "${trimspace(replace(var.auth_public_key, "\r", ""))}\n"
    RNV_AUTH_BASE_URL            = var.auth_url
    RNV_AUTH_AUDIENCE            = "${var.auth_url}/mcp"
  }
}

# The function's execution role, made by bootstrap (Session 2's D5): read by
# name, so the stack passes a role and never makes one.
data "aws_iam_role" "function" {
  name = local.function_role
}

# The image, read from the repository by name and digest: a plan against a
# digest ECR does not hold fails here, before anything is changed.
data "aws_ecr_image" "app" {
  count = local.by_digest ? 1 : 0

  repository_name = local.name
  image_digest    = var.image
}

# Made before the function, so Lambda never makes it (the function's role
# cannot: it may only write streams and events into this group).
resource "aws_cloudwatch_log_group" "app" {
  name              = local.log_group_name
  retention_in_days = 14 # D3
}

resource "aws_lambda_function" "app" {
  function_name = local.function_name
  description   = "rnv-color-mcp behind the Lambda Web Adapter, from ECR by digest"
  role          = data.aws_iam_role.function.arn

  package_type  = "Image"
  image_uri     = local.image_uri
  architectures = ["x86_64"]

  # D2: about one full vCPU for a Python process importing FastMCP, and a
  # timeout far above the 1.05 s it took to answer locally. Measured on Lambda
  # by the post-apply probe's "first answer after" line and the function's log.
  memory_size = 1024
  timeout     = 30

  # No reserved concurrency (Session 1's D2): the account's limit is 10, and
  # none of it can be reserved.

  environment {
    variables = local.environment
  }

  depends_on = [aws_cloudwatch_log_group.app]
}

# Public at AWS's level (decision 7), buffered (decision 17). Since Session 6
# the server's own auth refuses a call without a token; AWS lets it through.
# Replacing this resource makes a new URL, which the function's RNV_AUTH_*
# would not name until the next apply (D2): the plan shows it, and the live
# probe fails on the old audience.
resource "aws_lambda_function_url" "app" {
  function_name      = aws_lambda_function.app.function_name
  authorization_type = "NONE"
  invoke_mode        = "BUFFERED"
}

# A new function URL needs both statements, or callers get 403 (AWS, "Control
# access to Lambda function URLs", read 3 December 2026). AWS adds them itself
# only when the URL is made in the console or by SAM; through the API, as here,
# they are the caller's to add. Provider 6.74.0 writes them as
# function_url_auth_type on lambda:InvokeFunctionUrl, and
# invoked_via_function_url on lambda:InvokeFunction (aws_lambda_permission,
# read the same day).
#
# The statement ids are not AWS's defaults (FunctionURLAllowPublicAccess and
# FunctionURLInvokeAllowPublicAccess): the provider's page for
# aws_lambda_function_url says AWS adds those on creation, where AWS's own page
# says it does not through the API. Under other ids, either way, the two never
# collide.

# Anyone may call the URL, and only while its auth type is NONE.
resource "aws_lambda_permission" "url_public" {
  statement_id           = "PublicInvokeFunctionUrl"
  action                 = "lambda:InvokeFunctionUrl"
  function_name          = aws_lambda_function.app.function_name
  principal              = "*"
  function_url_auth_type = "NONE"
}

# Anyone may invoke the function, but only through its URL: never by Invoke
# directly (the lambda:InvokedViaFunctionUrl condition).
resource "aws_lambda_permission" "url_invoke" {
  statement_id             = "PublicInvokeFunctionViaUrl"
  action                   = "lambda:InvokeFunction"
  function_name            = aws_lambda_function.app.function_name
  principal                = "*"
  invoked_via_function_url = true
}
