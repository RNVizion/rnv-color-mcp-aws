# Bootstrap: everything CI needs to reach AWS with no stored key (Phase 2).
#
# Applied once, by hand, in AWS CloudShell (README, "Bootstrap, once"). Nothing in
# CI can change it: the plan role only reads, and the deploy role cannot touch IAM
# or anything made here (D4).

terraform {
  required_version = "= 1.17.2"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.74.0"
    }
  }

  # Partial: the bucket is given at `init` (-backend-config="bucket=..."), from
  # `terraform output -raw state_bucket` in CloudShell and from the repository
  # variable TF_STATE_BUCKET in CI. Its name is never written in a file (D1).
  backend "s3" {
    key          = "bootstrap/terraform.tfstate"
    region       = "us-east-2"
    use_lockfile = true
    encrypt      = true
  }
}

provider "aws" {
  region = "us-east-2"
}
