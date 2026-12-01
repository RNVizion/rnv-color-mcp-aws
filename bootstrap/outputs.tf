# Copied by hand from CloudShell into GitHub's repository variables (Y10), never
# into a file: an ARN carries the account's number (decision 14).

output "state_bucket" {
  description = "The state bucket: TF_STATE_BUCKET"
  value       = aws_s3_bucket.state.bucket
}

output "plan_role_arn" {
  description = "The plan role: AWS_PLAN_ROLE_ARN"
  value       = aws_iam_role.plan.arn
}

output "deploy_role_arn" {
  description = "The deploy role: AWS_DEPLOY_ROLE_ARN"
  value       = aws_iam_role.deploy.arn
}

output "ecr_repository_url" {
  description = "The ECR repository the image is pushed to"
  value       = aws_ecr_repository.app.repository_url
}
