# The inputs, each given by the workflows and never written in a file: which
# image in ECR the function runs, and (Session 6's D1) the two the server's own
# auth needs.
#
# deploy.yml always gives a digest, the one ECR reports for the tag it pushed or
# found (D4): the function is deployed by digest, never by tag. A tag is accepted
# only so that pr.yml can plan a first deploy before ECR holds any image of this
# commit's (D6): its plan then says which it planned against.

variable "image" {
  description = "The image's digest in ECR (sha256:<64 hex>); for a plan before the first push only, the tag deploy.yml will push (<pin 12>-<Dockerfile 12>)"
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^sha256:[0-9a-f]{64}$", var.image)) || can(regex("^[0-9a-f]{12}-[0-9a-f]{12}$", var.image))
    error_message = "image must be a digest, sha256:<64 hex>, or a tag, <12 hex>-<12 hex>."
  }
}

# Session 6's D1: the server's own auth (rnv-color-mcp's server.py, _build_auth).
# The key Chris made on his PC (D3), from the repository secret
# RNV_AUTH_PUBLIC_KEY: the public half alone. An RSA 2048 public key in PEM,
# as `openssl pkey -pubout` writes it, or refused here, before the server
# could refuse to start on Lambda. GitHub may give a pasted secret back with
# CRLF line ends, so a CR is allowed here and taken out in main.tf.
#
# Sensitive, though the key is public: Terraform prints a refused value in its
# error, so the signing key pasted into this secret by mistake would reach
# pr.yml's log and summary. Sensitive, a plan still names RNV_AUTH_PUBLIC_KEY
# in the function's environment, with its value hidden.
variable "auth_public_key" {
  description = "The PEM public key (RSA 2048) the server verifies tokens with: the repository secret RNV_AUTH_PUBLIC_KEY"
  type        = string
  nullable    = false
  sensitive   = true

  validation {
    condition = (
      can(regex("^-----BEGIN PUBLIC KEY-----\\r?\\n([A-Za-z0-9+/=]+\\r?\\n)+-----END PUBLIC KEY-----\\s*$", var.auth_public_key))
      && length(replace(replace(replace(var.auth_public_key, "/-----[A-Z ]+-----/", ""), "\r", ""), "\n", "")) == 392
      && startswith(replace(replace(replace(var.auth_public_key, "/-----[A-Z ]+-----/", ""), "\r", ""), "\n", ""), "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEA")
    )
    error_message = "auth_public_key must be an RSA 2048 public key in PEM (-----BEGIN PUBLIC KEY-----), as `openssl pkey -pubout` writes it."
  }
}

# The function URL, by which the server names itself and its tokens' audience
# (D2). The URL is made from the function, so the function cannot name it in
# the same plan: the workflows read it from the stack's state before they plan
# or apply, and give it here without its trailing slash. Only this region's
# function URL form is accepted, so nothing else can be passed as the audience.
#
# Sensitive, as the function_url output is (outputs.tf, D8): a plan names
# RNV_AUTH_BASE_URL and RNV_AUTH_AUDIENCE and prints neither value, so the URL
# is kept out of a plan by Terraform, not by the workflows' masking alone.
variable "auth_url" {
  description = "The function URL, https://<url-id>.lambda-url.us-east-2.on.aws, no trailing slash: read from the stack's state by the workflows"
  type        = string
  nullable    = false
  sensitive   = true

  validation {
    condition     = can(regex("^https://[a-z0-9]+\\.lambda-url\\.us-east-2\\.on\\.aws$", var.auth_url))
    error_message = "auth_url must be this region's function URL, https://<url-id>.lambda-url.us-east-2.on.aws, with no trailing slash."
  }
}
