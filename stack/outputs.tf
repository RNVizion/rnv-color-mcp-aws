# A function URL carries no account number. It is still written nowhere in this
# repository (D8): deploy.yml puts it in its run's summary, and only there.

output "function_url" {
  description = "The function URL"
  value       = aws_lambda_function_url.app.function_url
}

output "image_digest" {
  description = "The digest the function runs (null only in a plan against a tag)"
  value       = local.by_digest ? data.aws_ecr_image.app[0].image_digest : null
}
