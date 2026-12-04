# A function URL carries no account number. It is still written nowhere in this
# repository, nor in a run's log or summary (D8, Codex #5): the output is
# sensitive, so plan and apply print "(sensitive value)", and deploy.yml reads it
# with `terraform output -raw` and masks it before anything can print it.

output "function_url" {
  description = "The function URL"
  value       = aws_lambda_function_url.app.function_url
  sensitive   = true
}

output "image_digest" {
  description = "The digest the function runs (null only in a plan against a tag)"
  value       = local.by_digest ? data.aws_ecr_image.app[0].image_digest : null
}
