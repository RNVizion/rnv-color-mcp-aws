# The one input: which image in ECR the function runs. Given by the workflows,
# never written in a file.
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
