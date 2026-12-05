# Deploy Resolvr AI

The deployment runs one Express web process, one private FastAPI process, and a Python Investigator subprocess per completed scan. Express serves the dashboard and CampusConnect, queues scans in-process, and invokes the TypeScript Scanner compiled to JavaScript. The Scanner runs Chromium with Playwright and axe-core. FastAPI owns proposals and reviewer decisions. Both stores use SQLite on a persistent disk.

| Component | Runtime and entry point |
| --- | --- |
| Express and dashboard | Node 24 in Docker. `node backend/server.js` or `npm --prefix backend start`. Express serves `/dashboard/` and the same-origin `/api/`. |
| Investigator | Python 3.11+. Express sends scan JSON on stdin to `python backend/investigate_scan.py`. Offline guidance uses Pydantic and the included WCAG rules. Gemini is optional. |
| Remediation | FastAPI and Pydantic. `python -m uvicorn remediation.app:app --host 127.0.0.1 --port 8001 --workers 1`. The container publishes only the Express port. |
| Scanner | `npm --prefix scanner ci` and `npm --prefix scanner run build`. Express imports `scanner/dist/index.js`. The image installs Chromium and libraries using the locked Playwright package. |
| CampusConnect | Express serves `/campusconnect/`. The six pages and their assets are seeded onto the disk. The dashboard's demo shortcut reads its URL from Express. |

## Render

1. Push the prepared branch to your repository. In Render, choose **New → Blueprint**, connect the repo, and deploy the branch containing `render.yaml`. The Blueprint provisions one paid Standard Docker web service, a 1 GB persistent disk at `/var/data`, a generated reviewer password, and an HTTP health check.
2. Open `https://<your-service>.onrender.com/campusconnect/` for the public demo. Open `/dashboard/` on the same host and sign in as `reviewer` using the generated `RESOLVR_REVIEW_PASSWORD` in Render's environment settings. Limit access to that password to people authorized to approve changes.
3. Run the smoke check below. Review the suggested diff in the dashboard, approve it, and select **Rescan patched demo**. Select **Apply to demo source** only when you intend to change the hosted demo. The preview scans a temporary in-memory version and applying a fix writes the reviewed snippet to disk with a backup.

To check the Blueprint with the Render CLI before deployment, run `render blueprints validate ./render.yaml`. The attached disk requires a single instance. A deploy or restart interrupts active scans, which the backend marks failed on startup. Submit them again after the service is healthy. Files under `/var/data` survive restarts and deploys. This includes both databases, the hosted demo files, and backups of applied changes. To roll back a reviewed HTML edit, restore its backup during maintenance. On later releases the startup script seeds missing demo files and keeps files already on disk, including any approved edits. To roll forward an existing demo file from a new image, back up the deployed copy and reconcile the two versions during maintenance.

## Free CampusConnect site

In Render, choose **New → Blueprint**, connect the branch with the deployment files, and set **Blueprint Path** to `render.free.yaml`. Review the resources before deploying. This Blueprint publishes the six CampusConnect pages as a free Static Site. Open the resulting Render URL at its root.

Use the local Docker workflow below for the dashboard and scanner. The full Docker workflow lost its connection during local tests under Render's Free web service CPU and memory limits, and Free services lack persistent disks. [Render Free limits](https://render.com/docs/free)

## Docker smoke test

Use a fresh volume so the intentional accessibility fixtures are present.

```sh
docker build -t resolvr-ai:production .
docker volume create resolvr-data
export RESOLVR_REVIEW_PASSWORD="$(openssl rand -hex 32)"
docker run -d --name resolvr-ai -p 127.0.0.1:10000:10000 \
  --mount source=resolvr-data,target=/var/data \
  -e RESOLVR_REVIEW_PASSWORD -e RESOLVR_PUBLIC_ORIGIN=https://resolvr.example \
  -e RESOLVR_DEMO_PREVIEW=1 resolvr-ai:production
curl --fail http://127.0.0.1:10000/health
node deploy/smoke.mjs http://127.0.0.1:10000
```

For a deployed instance, run `node deploy/smoke.mjs https://<your-service>.onrender.com` with the reviewer password set in your shell. The smoke check requires an unmodified homepage search fixture and exercises the full workflow through preview verification. It leaves the demo bytes intact. The local URL above is for an isolated loopback smoke test. On a public host, terminate TLS before routing traffic to Express and set the actual HTTPS origin.

To verify persistence, note the approved request ID printed by the smoke check, restart the container using `docker restart resolvr-ai`, then look up `/api/remediation/status/<request-id>` using the authenticated dashboard session or an authenticated API client.

## Environment variables

| Name | Deployment value |
| --- | --- |
| `RESOLVR_REVIEW_PASSWORD` | Required in production. Render generates it. Set a random value of at least 24 characters for standalone Docker. Supply via platform secrets or pass an already-exported environment variable to Docker. |
| `RESOLVR_PUBLIC_ORIGIN` | Canonical HTTPS origin without a path or trailing slash. Render supplies `RENDER_EXTERNAL_URL` as the default. Set it for a custom domain and use that domain for the dashboard. |
| `RESOLVR_DEMO_PREVIEW` | Set to `1` to enable approved preview and apply actions. The Blueprint sets it. |
| `AI_PROVIDER` | `none` by default. For optional Gemini analysis set `gemini`, select an available model with `AI_MODEL`, and add `GEMINI_API_KEY` in the host's secret settings. This sends selected finding evidence to Gemini. |
| `AI_MAX_CALLS`, `INVESTIGATOR_TIMEOUT_MS` | Optional. Default to 3 model calls per scan and 30,000 ms for the Investigator. |
| `RATE_LIMIT_WINDOW_MS`, `RATE_LIMIT_MAX`, `SERVICE_TIMEOUT_MS` | Optional. Default to 900,000 ms, 100 requests per rate-limit window, and 30,000 ms for remediation calls. |
| `NODE_ENV`, `PORT`, `HOST` | The image sets production mode and port 10000 by default. Express binds to all interfaces in production. Render supplies the port. |
| `RESOLVR_DB_PATH`, `REMEDIATION_DB_PATH`, `RESOLVR_DEMO_ROOT`, `RESOLVR_BACKUP_DIR` | The entry point sets paths under `/var/data`. Configure writable, persistent locations when running the processes directly. |
| `REMEDIATION_SERVICE_URL`, `RESOLVR_PYTHON` | The entry point sets the private FastAPI URL and the virtualenv interpreter. For direct startup configure the trusted FastAPI endpoint URL and the Python interpreter. |
| `RESOLVR_SCAN_ORIGIN`, `CORS_ORIGINS` | Development only. The former permits one operator-approved origin. The latter configures local cross-origin API access. |

Keep keys out of Git, Docker build arguments, and screenshots. The Docker build context excludes environment and database files. Hosted access uses HTTPS and a single shared reviewer account. For a deployment requiring individual reviewer attribution, configure identity-backed access before sharing the service with multiple reviewers.

## Scan scope and approvals

Hosted scans accept only the six bundled CampusConnect routes on the configured public origin. For Chromium the backend supplies those HTML, CSS, and SVG assets directly, with other requests blocked. The public hostname identifies the page in findings and is never fetched by the hosted Scanner. The offline browser uses no Chromium sandbox because it renders these trusted assets in a container without relying on host user-namespace support. Keep this mode limited to trusted bundled assets. The CLI and non-production backend retain their existing sandboxed, same-origin scan workflows for locally authorized targets. Hosting arbitrary authorized customer sites needs a separate sandboxed browser with enforced outbound network policy and explicit per-target authorization.

An authenticated reviewer must approve a proposal before either preview or application. Hosted application is limited to a bundled HTML page and requires the original snippet to match exactly once. FastAPI is internal, and the public backend exposes demo application and preview through the reviewer-gated routes. The hosted workflow provides single-instance audit state and backups. Use platform backup and restore procedures for the disk.

## Vercel Services assessment

Vercel Services can route Express and FastAPI under one domain. Its OCI container support can package Chromium and its system libraries, and managed browser integrations are also available. The OCI container still runs as a Vercel Function. The current asynchronous scan lifecycle relies on a long-running Node process, a local Python child process, and SQLite plus editable demo files. Vercel Functions provide temporary write space, so the file-based workflow cannot persist there through Services configuration alone. A Vercel design would need durable storage, an external worker or durable job execution, and a separately verified Chromium runner. This repo uses a Dockerfile and Render Blueprint instead. [Vercel Services](https://vercel.com/docs/services) · [Vercel runtimes](https://vercel.com/docs/functions/runtimes) · [Vercel OCI container support](https://vercel.com/kb/guide/does-vercel-support-docker-deployments) · [Render Blueprint reference](https://render.com/docs/blueprint-spec) · [Render persistent disks](https://render.com/docs/disks)
