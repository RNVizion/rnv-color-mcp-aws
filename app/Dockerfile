# rnv-color-mcp, run the Lambda way.
#
# The build context is a checkout of rnv-color-mcp at the commit in app/PIN, not
# this repository: CI makes it with git, and locally it is the rnv-color-mcp
# clone itself:
#
#   docker build -t rnv-color-mcp-aws:probe -f ../rnv-color-mcp-aws/app/Dockerfile .
#
# Written against rnv-color-mcp's own Dockerfile as read at the pin, and differing
# from it on purpose (D5): that file makes a uid-1000 user, installs with
# `pip install --user` into its home, and keeps palettes under the app tree. Here
# everything is installed as root and owned by root; the container is run
# read-only as a user that owns nothing in it (--user 993:990, as Lambda runs a
# function as a user of its own), with /tmp its one writable path.

# The base, pinned by its index digest (Session 5's D1), read by Chris from
# Docker Hub's page for the tag, not by the run that builds: the tag names it,
# the digest is what is pulled, as the adapter's below. The same index as the
# probe's runner in image.yml and deploy.yml.
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

# The Lambda Web Adapter (D3), pinned by the digest Session 1's build showed (Y6):
# the tag names it, the digest is what is pulled.
COPY --from=public.ecr.aws/awsguru/aws-lambda-adapter:1.1.0@sha256:17cfd08eff1dfea3f6a9a1e9c65fdac80aa4919b6085e746615530f43f57d2f1 /lambda-adapter /opt/extensions/lambda-adapter

WORKDIR /var/task

# Installed as root, hash-checked: requirements.txt carries a hash for every
# pin, which puts pip in hash-checking mode.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Decision 17's environment, exactly.
ENV FASTMCP_STATELESS_HTTP=true \
    FASTMCP_JSON_RESPONSE=true \
    RNV_PALETTE_STORE=/tmp/palettes.json \
    PORT=7860 \
    AWS_LWA_READINESS_CHECK_PATH=/.well-known/glama.json

EXPOSE 7860

CMD ["python", "server.py"]
