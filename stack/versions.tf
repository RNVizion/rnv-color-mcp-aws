# The stack: the service itself (Phase 3). Applied only by deploy.yml, on a push
# to main, with the deploy role; planned on every pull request with the plan role.

terraform {
  required_version = "= 1.17.2"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.74.0"
    }
  }

  # Partial: the bucket is given at `init` (-backend-config="bucket=..."), from
  # the repository variable TF_STATE_BUCKET. Its name is never written in a file.
  backend "s3" {
    key          = "stack/terraform.tfstate"
    region       = "us-east-2"
    use_lockfile = true
    encrypt      = true
  }
}

provider "aws" {
  region = "us-east-2"
}
