# rnv-color-mcp-aws

The second deployment of [rnv-color-mcp](https://github.com/RNVizion/rnv-color-mcp): the same server, built into a container image and run on AWS Lambda behind the AWS Lambda Web Adapter. The first deployment is the Hugging Face Space, which remains the public one. Nothing public names this deployment.

This repository holds no server code. It builds `rnv-color-mcp` at the commit in [`app/PIN`](app/PIN) and never changes it. If the server needs a change to run this way, that change belongs to `rnv-color-mcp`'s owner and is not made here.

## What is here

| Path | What it is |
|---|---|
| `app/Dockerfile` | The image: `python:3.13-slim`, the Lambda Web Adapter 1.1.0, `rnv-color-mcp` installed as root from the build context, and stateless JSON-response HTTP with palettes in `/tmp` |
| `app/PIN` | The `rnv-color-mcp` commit the image is built from |
| `scripts/probe.py` | Probes a running image from outside, using the standard library only. Prints one line per probe and ends with `probe: N passed, M failed` |
| `scripts/test_probe.py` | The probe's tests, run against a stand-in server, showing that each probe can fail |
| `.github/workflows/image.yml` | Runs on every pull request and every push to `main`: builds the image, runs it as Lambda would, tests the probe and probes the image |

## Build and probe it locally

With Docker Desktop running, from the `rnv-color-mcp` clone (the build context), checked out at the commit in `app/PIN`:

```
cd C:\RNV\Dev\software\ai-services\rnv-color-mcp
git rev-parse --short HEAD
docker build -t rnv-color-mcp-aws:probe -f ..\rnv-color-mcp-aws\app\Dockerfile .
docker run -d --name rnvprobe --read-only --tmpfs /tmp --user 993:990 -p 7860:7860 rnv-color-mcp-aws:probe
python ..\rnv-color-mcp-aws\scripts\probe.py http://localhost:7860
docker rm -f rnvprobe
```

The second line must print the commit in `app/PIN`. The container runs read-only, with `/tmp` as its only writable path, as a user that owns nothing in the image, as Lambda would run it. If that user cannot read what was installed as root, the probe fails.

The probe's own tests need nothing but Python:

```
python scripts/test_probe.py
```

## How this image differs from rnv-color-mcp's own Dockerfile

`rnv-color-mcp`'s Dockerfile was written for its Hugging Face Space. It creates a uid-1000 `user`, installs with `pip install --user` into that user's home, and keeps palettes at `/home/user/app/data/palettes.json`. This image installs as root into the system site-packages and is run as `--user 993:990`. Palettes go to `/tmp/palettes.json` and are not durable without `HF_TOKEN`. It also sets `FASTMCP_STATELESS_HTTP`, `FASTMCP_JSON_RESPONSE` and the adapter's readiness path.

## Decisions

The decisions table comes in Session 4.
