# Names, and the account's number read from AWS: never written here (D1).

data "aws_caller_identity" "current" {}

data "aws_partition" "current" {}

data "aws_region" "current" {}

locals {
  account   = data.aws_caller_identity.current.account_id
  partition = data.aws_partition.current.partition
  region    = data.aws_region.current.region

  # The GitHub repository whose workflows may assume the roles.
  github_repository = "RNVizion/rnv-color-mcp-aws"

  # What Session 3's stack will make, by name, so each role can be limited to it.
  name           = "rnv-color-mcp-aws"
  function_name  = "rnv-color-mcp-aws"
  log_group_name = "/aws/lambda/rnv-color-mcp-aws"

  # Roles made here, by name. ARNs are built from names (not from the resources)
  # so a role's policy can name itself and the others without a cycle.
  plan_role_name     = "rnv-color-mcp-aws-plan"
  deploy_role_name   = "rnv-color-mcp-aws-deploy"
  function_role_name = "rnv-color-mcp-aws-fn"

  # State keys: one per configuration in this repository.
  bootstrap_state_key = "bootstrap/terraform.tfstate"
  stack_state_key     = "stack/terraform.tfstate"

  role_arn_prefix = "arn:${local.partition}:iam::${local.account}:role"
  plan_role_arn   = "${local.role_arn_prefix}/${local.plan_role_name}"
  deploy_role_arn = "${local.role_arn_prefix}/${local.deploy_role_name}"
  fn_role_arn     = "${local.role_arn_prefix}/${local.function_role_name}"

  function_arn = "arn:${local.partition}:lambda:${local.region}:${local.account}:function:${local.function_name}"

  log_group_arn = "arn:${local.partition}:logs:${local.region}:${local.account}:log-group:${local.log_group_name}"
}
