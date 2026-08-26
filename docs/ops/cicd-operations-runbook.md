# CI/CD Operations Runbook

Last updated: 2026-08-27

Use this file as the operational checkpoint for the first GHCR and AWS SSM release.
It records only public identifiers and configuration. Never add API keys, DuckDNS tokens,
AWS credentials, or `.env` contents here.

## Architecture

```text
push to main
  -> GitHub Actions: pytest
  -> build and publish ghcr.io/vuong020304/customer-intelligence:<commit SHA>
  -> GitHub OIDC assumes customer-intelligence-github-deploy
  -> AWS SSM AWS-RunShellScript on i-08e9a870e2574926d
  -> /opt/customer-intelligence/scripts/deploy-production.sh
  -> Docker Compose recreates API, Dashboard, and Caddy
```

- Public URL: `https://customer-intelligence.duckdns.org`
- AWS account: `816344831543`
- Region: `us-east-1`
- EC2 instance: `i-08e9a870e2574926d`
- GitHub repository: `vuong020304/Customer-Intelligence`
- Deploy role: `customer-intelligence-github-deploy`
- Image format: `ghcr.io/vuong020304/customer-intelligence:<40-character commit SHA>`
- GitHub Environment: `production`

## Current Checkpoint

| Item | State |
| --- | --- |
| CI/CD implementation committed and merged to `dev` | Complete |
| CI test run for the PR | Passed |
| AWS OIDC provider | Complete: `token.actions.githubusercontent.com` with audience `sts.amazonaws.com` |
| IAM deploy role and inline policy | Complete: `customer-intelligence-github-deploy` created with the restricted SSM policy |
| IAM trust policy for GitHub `production` | Complete: OIDC audience and immutable repository/environment subject applied |
| GitHub `production` environment variables | Complete: `AWS_REGION`, `EC2_INSTANCE_ID`, and `AWS_ROLE_TO_ASSUME` configured |
| GitHub `production` deployment branch restriction | Complete: only `main` is allowed |
| EC2 Git/Compose bootstrap | Complete: the historical bootstrap used `origin/dev` commit `7e3fb78`; Caddy is Compose-managed and public API, v1 docs, and Dashboard checks were confirmed |
| EC2 GitHub deploy key | Complete: registered read-only as `customer-intelligence-ec2` |
| EC2 preflight on 2026-08-24 | Git `2.53.0`, Docker `29.1.3`, and Compose v2 `2.40.3` are installed; use Docker through `sudo` because `ssm-user` cannot read its own Docker config |
| EC2 serving containers on 2026-08-24 | Compose-managed Caddy and local-image API/Dashboard are running; `/opt/customer-intelligence` retains runtime `.env.*` and `customer-intelligence.tar` |
| First merge from `dev` to `main` | Complete; the release deployed successfully |
| First GHCR publication | Complete: package `customer-intelligence` was made public manually |
| First SSM deployment | Complete: `safe.directory` is configured system-wide for `/opt/customer-intelligence` so the SSM user can run the deploy script |
| First AWS OIDC attempt | Complete: AWS trust policy now matches the public OIDC claims logged by the release |
| systemd pipeline timer | Confirmed 2026-08-25: enabled and active; next run 19:00 UTC; the scheduled execution is not independently verified |
| DuckDNS timer | Optional; not installed by design. Use only when EC2 has no Elastic IP and automatic DNS refresh is required |
| API/Dashboard serving from the S3 pointer, in code | Complete: pointer resolution, cache verification, readiness/fault split and Compose isolation are test-backed |
| Three live runs published to the bucket | Done: the six artifacts and the pointer are in the bucket |
| `.env.api` / `.env.dashboard` artifact settings on EC2 | Configured; API and Dashboard were cold-restarted and resolved the pointer |
| Runtime read-only IAM, separate from the publisher identity | In place for the runtime read path |
| EC2 smoke test against a real pointer | Done: the three hosted v1 routes answered `200`. A historical manual check; the formal receipt is recorded in the hosted-serving row below |
| Isolated `409 DATA_NOT_READY` smoke, in code | Complete, and reworked to run on a Docker-only host: the orchestration runs in a short-lived ops runner container built from `Dockerfile.ops`, so the EC2 host needs no Python — [isolated readiness smoke](isolated-readiness-smoke.md) |
| Ops runner image available on the host | Confirmed by the successful isolated smoke. The receipt records the target API image, not how the short-lived ops runner image was built; do not infer separate build provenance from the receipt |
| Isolated `409 DATA_NOT_READY` smoke, verified on AWS | **Verified.** Receipt committed at `docs/ops/evidence/isolated-readiness-20260826T041629Z/isolated_not_published_readiness_smoke.json`: `/health` answered `200`; all three v1 routes answered `409 DATA_NOT_READY`; `result = PASS`. It uses an empty isolated store and is not Team C acceptance evidence or a check of production bucket, pointer or runtime identity |
| Hosted serving smoke, in code | Complete: tool and offline tests are in the repository — [hosted serving smoke](hosted-serving-smoke.md) |
| Hosted serving smoke, verified against the deployment | **Verified.** Latest receipt committed at `docs/ops/evidence/hosted-smoke-20260826T051104Z/hosted_serving_smoke.json`: `/api/health` and all three v1 routes answered `200` over the public hostname, from snapshot `as_of_date 2026-08-26` / `data_version sprint1` / `rule_version 1.0`. It proves deployment, reverse proxy and serving runtime — and, as the receipt states in its own words, **not** that an external consumer such as Team C called the API |
| Deploy-script executable-bit fix | Complete: `0419acb` merged into `dev` as part of `7e3fb78`; source mode is `100755` |
| GHCR visibility workflow hotfix | Complete: `e390fd4` merged into `dev` as part of `a2ca8e8` |

## Completed Repository Work

- `.github/workflows/release.yml` tests on pushes to `main`, publishes an immutable GHCR image, assumes AWS through OIDC, sends an SSM command, and polls its result.
- GHCR package visibility is configured manually once in GitHub Package settings. The workflow does not call the failing package-visibility REST endpoint.
- `docker-compose.production.yml` runs API, Dashboard, and Pipeline from `IMAGE_REF`; only Caddy exposes ports `80` and `443`.
- `scripts/deploy-production.sh` fetches `origin/main`, resets only tracked files, pulls the immutable image, recreates serving containers, and checks `/api/health`.
- `scripts/deploy-production.sh` is tracked as executable (`100755`), so SSM can execute it after every `git reset --hard origin/main`.
- `Caddyfile` routes `/api/*`, `/v1/*`, `/openapi.json`, and `/docs/oauth2-redirect` to API. Dashboard owns the remaining paths.
- `src/customer_intelligence/pipelines/production.py` chooses the snapshot date in `Asia/Ho_Chi_Minh`.
- `publish-existing-artifacts` republishes three existing local runs without rerunning Team A; run it with `--dry-run` before any cloud write.
- `deploy/systemd/` contains the daily pipeline unit and optional DuckDNS units. DuckDNS treats only response body `OK` as success.
- Regression coverage includes the proxy routes, snapshot timezone, SSM `InvocationDoesNotExist` retry, and DuckDNS response requirement.

## Serving From the S3 Pointer

The deployed API and Dashboard do not read a pipeline workspace. When `ARTIFACT_BUCKET` is
set they resolve the pointer `<ARTIFACT_PREFIX>/published/current.json`, download the six
allowlisted artifacts into their own cache, verify every digest against the pointer and the
lineage across the two result reports, and only then serve. Details of the layout and the
publish side: [AWS artifact store](aws-artifact-store.md).

**Read this section as two separate claims.** What the repository can prove and what a
deployment has actually been configured to do are different things, and only the first is
covered by tests.

### Ready in the repository (test-backed)

| Behaviour | Where it is locked |
| --- | --- |
| The pointer supplies all three run IDs, and outranks any `*_RUN_ID` left in the environment | `tests/unit/test_artifact_store.py::test_the_pointer_outranks_any_run_id_left_in_the_environment` |
| A Sprint 2 route and a v1 route answer `200` from a snapshot downloaded through the pointer, with matching run ID, `as_of_date` and request ID | `test_the_api_answers_200_from_a_snapshot_it_downloaded_through_the_pointer` |
| Repositories read the verified cache, never a local `data/output` or `data/reports` | both tests above assert the configured local directories are never created |
| No pointer yet, data routes answer not-ready and `/health` stays `200` | `test_the_sprint2_customer_routes_answer_not_ready_within_their_contract` |
| Missing bucket, denied identity, bad checksum, broken lineage, incomplete snapshot, missing client library: `500 INTERNAL_ERROR` on all eight data routes, `/health` `200`, no infrastructure detail in the body | `test_a_broken_store_is_an_error_state_not_a_readiness_state`, `test_a_missing_bucket_answers_500_on_all_eight_data_routes`, `test_an_incomplete_snapshot_answers_500_on_all_eight_data_routes`, `test_the_api_still_starts_when_the_provider_library_is_missing` |
| Dashboard loads the snapshot the pointer names, and stops serving it the moment the store cannot vouch for it | `test_the_dashboard_loads_the_snapshot_named_by_the_pointer`, `test_the_dashboard_does_not_keep_serving_a_snapshot_the_store_lost` |
| API, Dashboard and Pipeline each cache into `/data/artifact-cache` on a volume of their own, and neither serving container publishes a port beyond `127.0.0.1` | `tests/ops/test_docker_packaging.py::test_production_compose_uses_pinned_image_and_isolates_pipeline_execution` |

No test in this repository contacts AWS or Team A. They run against a fake S3 client and
`tmp_path`.

### Not proven from the repository (EC2 and IAM)

The runtime `.env.*` files live only on the instance and are outside Git, so nothing below
can be verified by reading this repository. Each item needs a human to confirm it on the
instance.

The deployment has since been configured and the hosted routes were seen answering `200`,
which means these were satisfied in practice at least once. They stay listed because
"satisfied once, reported by hand" and "checked" are different things: nothing in this
repository can re-confirm them, and a later change to an `.env.*` file would not show up
here.

| Item | What has to be true |
| --- | --- |
| `.env.api` and `.env.dashboard` exist on the instance | Both set `ARTIFACT_BUCKET` and `ARTIFACT_PREFIX`; `ARTIFACT_ENDPOINT_URL` stays empty for real AWS S3; `AWS_DEFAULT_REGION` is set |
| Neither file sets the three `*_RUN_ID` variables | A convention, not a safety mechanism: with a bucket configured the pointer overwrites whatever those variables hold, so a leftover value is ignored rather than honoured. Leaving them empty keeps the file honest about where the run IDs come from, and keeps a serving container from looking as though it could fall back to a local run |
| `TEAM_A_API_KEY` appears in neither file | It is a pipeline-only outbound credential. API and Dashboard never call Team A |
| `CUSTOMER_INTELLIGENCE_API_KEY` appears only in `.env.api` | It is the inbound key the API checks. Dashboard and Pipeline have no use for it |
| No static AWS access key in any of the three files, the image, or Compose | Credentials come from the instance profile |
| Runtime IAM is read-only | `s3:GetObject` on the pointer and on `output/*` and `reports/*` only. No `PutObject`, no `DeleteObject`, no `ListBucket`, no bucket admin |
| The publisher is a different identity | Runtime read and publisher write are never the same role |
| Bucket is private with the conditional-write and deny-delete policy applied | See [AWS artifact store](aws-artifact-store.md) |

### Prerequisite before any EC2 smoke test — met

The three verified live runs are published to the bucket, so a pointer exists and the data
routes serve from it:

```text
20260824T041940Z-9f58f1ce
20260824T072813Z-fa4ee178
20260824T073029Z-017b1ad3
```

They were published with `customer-intelligence publish-existing-artifacts` after a
`--dry-run` rehearsal. That command, its preconditions and its credential rules are
documented in [AWS artifact store](aws-artifact-store.md); it is an operational step, never
part of CI.

Republishing the same run IDs with different bytes is refused, and the pointer is the only
mutable object, so this state is not something a later run silently overwrites.

### Post-merge operational checklist

Run in order. Stop at the first failure rather than working around it. Do not paste bucket
names, account IDs, endpoints, keys or `.env` contents into tickets or chat.

1. Confirm the release deployed and the containers are running.
2. Confirm `/health` answers `200` through the proxy.
3. Confirm the pointer exists in the bucket and names the three run IDs above.
4. Restart the API and Dashboard containers so they resolve the pointer from a cold cache;
   a cold start is the case worth testing, because it exercises the download and the digest
   check rather than a cache that was already warm.
5. Confirm a data route answers with data rather than a readiness or error status, using the
   inbound API key from a shell that does not persist history.
6. Confirm the Dashboard renders a snapshot and reports the same run IDs.
7. Confirm the cache directory inside each serving container holds the six artifacts, and
   that the two containers have separate volumes.
8. Record the outcome in the checkpoint table below, distinguishing "configured" from
   "verified serving".

If step 3 shows no pointer, stop: that is the publish prerequisite, not a deployment fault.
If a data route answers `500`, treat it as an infrastructure fault -- IAM, integrity or
lineage -- and do not restart the container hoping it clears; the message is deliberately
free of detail, so diagnose from the bucket side.

## OIDC Trust Subject

GitHub issued this immutable `sub` for the `production` environment. The IAM trust policy must match it exactly:

```text
repo:vuong020304@127719329/Customer-Intelligence@1307455054:environment:production
```

## EC2 Deploy Key Record

- GitHub deploy-key title: `customer-intelligence-ec2`
- Public-key fingerprint: `SHA256:wBXSNvQv6LfWLj8SpPefc8wo0BHClOUYWV3cbZOa7aU`
- Public key:

```text
ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIJoirohy19FIocS0F2jq8emW3F3H56wUNYsbrXWI3Lst customer-intelligence-ec2
```

- Private key location: `/root/.ssh/customer-intelligence-deploy`
- The private key must stay root-owned, mode `600`, and outside Git, chat, backups of the repository, and GitHub secrets.

## First Release Checklist

This is the historical setup checklist. Sections 1 through 6 are complete; subsequent merges to `main` deploy automatically.

The executable-bit fix is merged in `dev` as `0419acb`, and `/opt/customer-intelligence` is a system-wide Git safe directory for the SSM user.

### 1. Create the AWS OIDC Provider

AWS Console: **IAM -> Identity providers -> Add provider**.

- Provider type: `OpenID Connect`
- Provider URL: `https://token.actions.githubusercontent.com`
- Audience: `sts.amazonaws.com`
- Tags: leave empty

Click **Add provider**. The provider ARN must be:

```text
arn:aws:iam::816344831543:oidc-provider/token.actions.githubusercontent.com
```

### 2. Create the GitHub Deployment Role

AWS Console: **IAM -> Roles -> Create role -> Web identity**.

- Identity provider: `token.actions.githubusercontent.com`
- Audience: `sts.amazonaws.com`
- Role name: `customer-intelligence-github-deploy`

After creating it:

1. Open **Trust relationships -> Edit trust policy** and replace the policy with `docs/ops/github-oidc-trust-policy.json`.
2. Open **Permissions -> Add permissions -> Create inline policy -> JSON** and paste `docs/ops/github-oidc-ssm-policy.json`.
3. Save the inline policy as `customer-intelligence-ssm-deploy`.

The trust policy intentionally permits only the GitHub `production` environment of this repository. The permissions policy intentionally permits SSM Run Command only for the production instance and document.

### 3. Configure GitHub Environment Variables

GitHub repository: **Settings -> Environments -> production**. Create the environment if it does not exist.

Add these **Environment variables** (not secrets):

| Name | Value |
| --- | --- |
| `AWS_REGION` | `us-east-1` |
| `EC2_INSTANCE_ID` | `i-08e9a870e2574926d` |
| `AWS_ROLE_TO_ASSUME` | `arn:aws:iam::816344831543:role/customer-intelligence-github-deploy` |

Do not add `CUSTOMER_INTELLIGENCE_API_KEY`, `TEAM_A_API_KEY`, DuckDNS token, AWS access keys,
or contents of `.env.*` to GitHub. The inbound key is consumed only by the API service;
`TEAM_A_API_KEY` is the separate outbound pipeline credential.

### 4. Bootstrap EC2 Through Session Manager

AWS Console: **EC2 -> Instances -> i-08e9a870e2574926d -> Connect -> Session Manager**.

The repository is private. Configure a read-only deploy key before adding its SSH remote. Do not enter a GitHub password or personal access token into the EC2 terminal.

Generate the root-owned key on EC2:

```bash
sudo install -d -m 700 /root/.ssh
sudo ssh-keygen -t ed25519 -f /root/.ssh/customer-intelligence-deploy -N '' -C customer-intelligence-ec2
sudo cat /root/.ssh/customer-intelligence-deploy.pub
```

GitHub repository: **Settings -> Deploy keys -> Add deploy key**.

- Title: `customer-intelligence-ec2`
- Key: paste the public key printed by the final command
- Leave **Allow write access** unchecked

Back on EC2, trust GitHub and configure root to use this key for every deployment fetch:

```bash
sudo ssh-keyscan github.com | sudo tee -a /root/.ssh/known_hosts >/dev/null
sudo tee /root/.ssh/config >/dev/null <<'EOF'
Host github.com
    HostName github.com
    User git
    IdentityFile /root/.ssh/customer-intelligence-deploy
    IdentitiesOnly yes
EOF
sudo chmod 600 /root/.ssh/config
```

The first deployment needs the deployment script on the host before `main` triggers the release workflow. Check out the candidate already in `dev`; the deploy script will switch tracked files to `origin/main` when the release runs.

```bash
sudo mkdir -p /opt/customer-intelligence
cd /opt/customer-intelligence
sudo git init
sudo git remote remove origin 2>/dev/null || true
sudo git remote add origin git@github.com:vuong020304/Customer-Intelligence.git
sudo git fetch origin dev
sudo git checkout -B main --force origin/dev
sudo chmod 755 scripts/deploy-production.sh
```

Do not run `git clean`. These ignored runtime files must remain on the host:

```text
.env.api
.env.dashboard
.env.pipeline
.env.deployment
```

Move the manually created Caddy container under Compose control. This briefly interrupts public traffic.

```bash
sudo docker stop customer-intelligence-caddy 2>/dev/null || true
sudo docker rm customer-intelligence-caddy 2>/dev/null || true
sudo docker compose --file /opt/customer-intelligence/docker-compose.production.yml up --detach caddy
sudo docker compose --file /opt/customer-intelligence/docker-compose.production.yml ps
```

Before continuing, create or update the API runtime secret without displaying its value:

```bash
sudoedit /opt/customer-intelligence/.env.api
sudo chmod 600 /opt/customer-intelligence/.env.api
```

The API `.env.api` must contain `CUSTOMER_INTELLIGENCE_API_KEY`,
`API_PUBLIC_PREFIX=/api`, and read-only S3 settings. Caddy strips `/api` before proxying
to the API container; the prefix is only for Swagger's relative `servers` URL.
`.env.dashboard` must not contain the inbound API key. Do not display either file's contents
in a terminal, chat, Git, or screenshot.

### 5. Merge `dev` Into `main`

1. Open the `dev -> main` pull request.
2. Confirm CI passes.
3. Merge the pull request.
4. Open **GitHub -> Actions -> Release Production** and wait for `Success`.

The release builds the image and runs the SSM deploy script. The GHCR package is already public; the script writes the exact immutable image reference to `/opt/customer-intelligence/.env.deployment` with mode `600`.

### 6. Verify the First Deployment

Run through Session Manager or a local terminal:

```bash
sudo docker compose --file /opt/customer-intelligence/docker-compose.production.yml ps
curl -fsS https://customer-intelligence.duckdns.org/api/health
curl -fsS https://customer-intelligence.duckdns.org/api/docs
curl -fsS https://customer-intelligence.duckdns.org/api/openapi.json
curl -fsS https://customer-intelligence.duckdns.org/v1/docs
curl -i https://customer-intelligence.duckdns.org/v1/customer/1/summary
read -r -s CUSTOMER_INTELLIGENCE_API_KEY
export CUSTOMER_INTELLIGENCE_API_KEY
curl -i -H "X-API-Key: $CUSTOMER_INTELLIGENCE_API_KEY" https://customer-intelligence.duckdns.org/v1/customer/1/summary
curl -i -H "X-API-Key: $CUSTOMER_INTELLIGENCE_API_KEY" https://customer-intelligence.duckdns.org/api/customer/1/score
curl -fsS https://customer-intelligence.duckdns.org/
```

Health and documentation must return `200`; the unkeyed v1 data call must return `401
API_KEY_INVALID`; keyed v1 and Sprint 2 calls must return their normal runtime status. The
key must not appear in command output, application logs, or response bodies.

For a failed workflow, open its SSM command output in GitHub Actions first. Do not rerun a workflow until the cause is understood.

### 7. Enable the Scheduled Services

Only enable the pipeline timer after `.env.pipeline` has the Team A credential and S3 write access.
The in-process reconciliation uses a throwaway key and must not require the hosted
`CUSTOMER_INTELLIGENCE_API_KEY`. Install and inspect the pipeline units:

```bash
sudo install -o root -g root -m 644 deploy/systemd/customer-intelligence-pipeline.service /etc/systemd/system/
sudo install -o root -g root -m 644 deploy/systemd/customer-intelligence-pipeline.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now customer-intelligence-pipeline.timer
sudo systemctl list-timers customer-intelligence-pipeline.timer
```

To publish artifacts from runs that already exist locally, use all three run IDs and rehearse
the local validation first. `--dry-run` does not contact Team A or the artifact store:

```bash
docker compose -f docker-compose.production.yml --profile pipeline run --rm pipeline \
  python -m customer_intelligence.cli publish-existing-artifacts \
  --source-run-id <source-run-id> \
  --score-dataset-run-id <score-dataset-run-id> \
  --recommendation-dataset-run-id <recommendation-dataset-run-id> \
  --dry-run
```

Only remove `--dry-run` after the local result lists the expected six artifacts and the
three run IDs have been checked. A real publish also requires the pipeline credential to have
S3 write access.

DuckDNS is not required by the API, Dashboard, or pipeline. Install it only when the EC2
instance has no Elastic IP and the public IP must be synchronized automatically after a
restart or stop/start. If the instance has an Elastic IP, skip the rest of this subsection.

Create the DuckDNS credential without putting the token in Git or GitHub:

```bash
sudo install -d -o root -g root -m 700 /etc/customer-intelligence
sudoedit /etc/customer-intelligence/duckdns.env
sudo chmod 600 /etc/customer-intelligence/duckdns.env
```

The file contains exactly these two variables:

```dotenv
DUCKDNS_TOKEN=<secret token>
DUCKDNS_DOMAIN=customer-intelligence
```

Install and start its timer:

```bash
sudo install -o root -g root -m 644 deploy/systemd/customer-intelligence-duckdns.service /etc/systemd/system/
sudo install -o root -g root -m 644 deploy/systemd/customer-intelligence-duckdns.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now customer-intelligence-duckdns.timer
sudo systemctl start customer-intelligence-duckdns.service
sudo systemctl status customer-intelligence-duckdns.service --no-pager
```

## Recovery Notes

- The deploy script uses `git reset --hard origin/main`, but never `git clean`; tracked deployment files are restored while ignored runtime credentials persist.
- The running application image is pinned by the commit SHA in `.env.deployment`. Do not replace it with `latest`.
- SSH port `22` stays closed. Use Session Manager for host administration.
- A failed pipeline does not publish a new S3 `current.json` pointer; serving applications continue using the previous published run.
- If SSM reports `detected dubious ownership in repository at '/opt/customer-intelligence'`, run `sudo git config --system --add safe.directory /opt/customer-intelligence` on EC2, then rerun the release.
- If an EC2 restart changes the public IPv4 and the optional DuckDNS timer is installed, DuckDNS updates it on boot and every five minutes. Verify DNS and HTTPS after a maintenance-window restart.
- If a release fails with `gh: Not Found (HTTP 404)` at a `gh api ... visibility=public` command, make the package public in GitHub Package settings and remove that workflow step before rerunning. Do not add a PAT or AWS credential to work around it.
