<img src="frontend/public/favicon.svg" width="44" height="44" alt="">

# VideoGrab

Self-hosted YouTube downloader with up to 1080p MP4, audio-only M4A, and live progress. The frontend and API run in one Docker container.

[Quick start](#quick-start) · [Deploy to Render](#deploy-to-render) · [Configuration](#configuration) · [API](#api) · [Testing](#testing)

- **Choose the source quality.** VideoGrab shows which resolutions are available, with file size estimates and reasons when a quality is unavailable.
- **Save one MP4 with audio.** FFmpeg combines compatible streams while preserving source resolution and frame rate. FFprobe checks the finished file before delivery.
- **Save audio only.** Choose **Audio only** after analysis to download the source AAC audio as an M4A when available.
- **Follow the job live.** See queue position, download progress, and the processing stage. Save the result directly through your browser.
- **Run a single container.** React, FastAPI, yt-dlp, Deno, FFmpeg, and FFprobe are packaged together. The service uses an in-memory queue and cleans up temporary files automatically.

## Quick start

With Docker and Compose v2 installed, run the following command from the project directory.

```sh
docker compose up --build -d
```

Open [http://127.0.0.1:8080](http://127.0.0.1:8080/). Paste a video link, select **Analyze Video**, choose an available resolution, then select **Download MP4** and **Save video**. For audio, select **Audio only**, then **Download M4A** and **Save audio**.

```sh
# Check service readiness and the installed media tools
curl --fail http://127.0.0.1:8080/api/v1/health

# Stop the service
docker compose down
```

<details>
<summary>Run the Docker image directly</summary>

```sh
docker build -t videograb .
docker run --rm --init --memory=512m --cap-drop=ALL \
  --security-opt=no-new-privileges -p 127.0.0.1:8080:8080 videograb
```

</details>

<details>
<summary>Run from source on Linux or macOS</summary>

Install Python 3.12, Node 22.12 or later in the Node 22 series, npm, FFmpeg and FFprobe, and Deno 2.3 or later. Put Deno on your `PATH`. [Deno installation](https://docs.deno.com/runtime/getting_started/installation/) · [yt-dlp runtime requirements](https://github.com/yt-dlp/yt-dlp/wiki/ejs) · [Vite requirements](https://vite.dev/guide/)

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r backend/requirements.txt
npm ci --prefix frontend
npm run build --prefix frontend
python -m backend.app
```

Open [http://127.0.0.1:8080](http://127.0.0.1:8080/). For frontend development, leave FastAPI running on port 8080 and run `npm run dev --prefix frontend` in another terminal. Vite proxies API requests to FastAPI.

</details>

## Supported videos

VideoGrab supports individual watch links, youtu.be short links, Shorts, and eligible completed livestreams. Standard quality options are **1080p, 720p, 480p, and 360p**. Availability depends on the source offering direct H.264 video and AAC audio within the configured limits. The default per-video limits are **15 minutes** and **150 MB**.

The service rejects playlist and channel downloads, active livestreams, DRM-protected videos, and videos that require an account or membership. A watch link with playlist parameters is processed as a single video. YouTube may rate-limit requests or block a hosting IP. VideoGrab reports those upstream errors and stops the request.

For your own uploads, YouTube Studio and Google Takeout provide official export options. [YouTube Studio](https://studio.youtube.com/) · [Google Takeout](https://takeout.google.com/)

## How it works

1. **Analyze.** FastAPI validates and normalizes the link to a YouTube video ID. yt-dlp queries the source in a short-lived subprocess. The service caches normalized metadata in memory.
2. **Process.** One Uvicorn process manages the bounded queue. A job refreshes the source metadata, downloads the selected streams in chunks, and uses FFmpeg to write a browser-friendly MP4. FFprobe verifies both tracks, their codecs, and the file’s dimensions and duration.
3. **Deliver.** The browser follows updates over server-sent events with a polling fallback. The file is streamed as a native browser download. Temporary files are removed after a successful transfer, on expiration, or when processing fails or is cancelled. An interrupted transfer can be restarted while the file is available.

### Security and privacy

- The outbound client validates HTTPS hosts and redirects, checks resolved addresses, and verifies TLS hostnames. Media tools receive local input paths.
- Job routes use independently generated IDs and tokens. A scoped HttpOnly cookie supports browser-native file downloads. The API checks browser origin and enforces request size limits.
- The runtime container uses an unprivileged user. Rate limits, queue capacity, disk budgets, runtime deadlines, and egress quotas bound processing.
- Thumbnail previews load from YouTube’s image host with referrer suppression. The hosting provider’s connection logging still applies.

## Deploy to Render

The Docker image contains both the React frontend and the FastAPI backend. Deploy it as a single web service.

### Docker Hub deployment

1. Create a `videograb` repository on Docker Hub.
2. From the project root, replace `YOUR_DOCKERHUB_USERNAME` and build and push the image. Use `sudo` for both Docker commands if your installation requires it. [Docker Buildx reference](https://docs.docker.com/reference/cli/docker/buildx/build/)

   ```sh
   docker login
   docker buildx build --platform linux/amd64 \
     --tag docker.io/YOUR_DOCKERHUB_USERNAME/videograb:latest --push .
   ```

3. In Render, select **New → Web Service → Existing Image**. Enter `docker.io/YOUR_DOCKERHUB_USERNAME/videograb:latest` and select **Connect**. For a private image, add a Docker Hub credential with pull access. [Render image deployment](https://render.com/docs/deploying-an-image#setup)
4. Select the **Free** plan. Under **Advanced**, set the health check path to `/api/v1/health` and add `VIDEOGRAB_TRUST_RENDER_INGRESS=true`. Then select **Deploy Web Service**. [Render web service setup](https://render.com/docs/web-services#deploy-your-own-code)

For updates, rebuild and push the same tag, then select **Manual Deploy → Deploy latest reference** in Render. [Render manual deployment](https://render.com/docs/deploying-an-image#triggering-a-deploy)

### GitHub Blueprint

1. Push the project to a GitHub repository with [`render.yaml`](render.yaml) at its root.
2. In the Render Dashboard, connect GitHub, choose **New → Blueprint**, and select the repository and branch. Confirm the preview shows one **Free** web service using the **Docker** runtime and the health path `/api/v1/health`. [Render Blueprint setup](https://render.com/docs/infrastructure-as-code)
3. Select **Deploy Blueprint**. [Render Blueprint schema](https://render.com/docs/blueprint-spec)

### Verify the deployment

Open the service URL shown in Render and verify that `/api/v1/health` returns HTTP 200 with `"ready":true`. Render provides the public URL and port. Set `VIDEOGRAB_PUBLIC_URL` if you use a custom HTTPS domain.

```sh
curl -fsS https://YOUR-SERVICE.onrender.com/api/v1/health
```

Test both download modes with a short video. For a landscape 1080p MP4, FFprobe should show a 1920 × 1080 H.264 video track and an AAC audio track. An audio-only M4A should have a single AAC track.

```sh
ffprobe -v error -show_entries stream=codec_type,codec_name,width,height \
  -of json "your-video.mp4"
ffprobe -v error -show_entries stream=codec_type,codec_name -of json "your-audio.m4a"
```

### If YouTube blocks the server

On cloud hosts such as Render, the downloader may show *“Google requires traffic verification for automated access from this server.”* YouTube has redirected the request to Google’s `/sorry` traffic check because the host’s shared datacenter IP is flagged. Code changes cannot clear this. The requests need to leave from a different IP.

Set `VIDEOGRAB_PROXY_URL` to a proxy with a residential or ISP IP. Use a **sticky** session, one IP for at least a few minutes, so a download isn’t interrupted midway. All YouTube metadata and media traffic then goes through the proxy. The browser and Render’s ingress are unaffected.

```sh
VIDEOGRAB_PROXY_URL=http://USER:PASS@proxy.example.com:8080   # HTTP CONNECT
VIDEOGRAB_PROXY_URL=socks5h://USER:PASS@proxy.example.com:1080 # SOCKS5, DNS resolved by the proxy
```

In Render, open the service, choose **Environment → Add Environment Variable**, add `VIDEOGRAB_PROXY_URL`, and save. Render redeploys the service. The log then shows `YouTube traffic is routed through a http proxy` (only the scheme is logged). If the proxy is down or rejects its credentials, the downloader says the server could not reach YouTube through its outbound proxy. Proxy traffic counts toward your proxy plan, roughly the size of each file plus a few hundred KB per analysis.

Datacenter proxies and free VPN exits are usually flagged too. Keep yt-dlp current, because YouTube changes often break older versions.

### Free-tier limits

As verified on December 1, 2026, a Render Free web service provides **512 MB RAM and 0.1 CPU**. A Hobby workspace costs **$0/month within included usage** and shares **750 free instance hours**, **5 GB outbound bandwidth**, and **500 Starter build minutes** per month. The service can sleep after 15 minutes of inactivity and typically takes about a minute to wake. Jobs and temporary files can be lost on a restart, redeploy, or sleep. [Render Free limits](https://render.com/docs/free) · [Render pricing](https://render.com/pricing) · [Compute allocations](https://render.com/articles/from-side-project-to-production-scaling-your-first-app)

With a payment method, published overage rates are **$0.15/GB** for public egress and **$5 per 1,000 Starter build minutes**. Without one, exhausted bandwidth can suspend free services and exhausted build minutes can pause new builds. Render can also suspend unusually high service-initiated traffic. VideoGrab uses outbound HTTPS. Render Free blocks outbound SMTP on ports 25, 465, and 587. The application quota covers MP4 and M4A transfers for the current process. Check Render’s dashboard for workspace-level usage and billing. [Outbound bandwidth](https://render.com/docs/outbound-bandwidth) · [Build pipeline](https://render.com/docs/build-pipeline) · [Acceptable Use Policy](https://render.com/acceptable-use)

## Configuration

Copy `.env.example` to `.env` to set local overrides. Docker Compose forwards the operational limits and public origin. [Environment defaults](.env.example) For a native run on a different port, export `PORT` in the shell.

| Variable | Default | Purpose |
| --- | --- | --- |
| `PORT` | `8080` | HTTP listen port. Render supplies this on deployment. |
| `VIDEOGRAB_MAX_DURATION_SECONDS` | `900` | Maximum source duration, including completed streams. |
| `VIDEOGRAB_MAX_FILE_BYTES` | `150000000` | Maximum combined input bytes and separately the maximum final file size. |
| `VIDEOGRAB_MAX_RESOLUTION` | `1080` | Highest eligible quality. Supported selectors are 360, 480, 720, and 1080. |
| `VIDEOGRAB_CONCURRENT_JOBS` | `1` | Number of active processing jobs. |
| `VIDEOGRAB_WAITING_JOBS` | `3` | Number of waiting jobs in addition to active jobs. |
| `VIDEOGRAB_DOWNLOADS_PER_HOUR` | `5` | Job creation attempts per IP per hour. |
| `VIDEOGRAB_ANALYSES_PER_HOUR` | `20` | Analysis attempts per IP per hour. |
| `VIDEOGRAB_CONCURRENT_ANALYSES` | `1` | Maximum concurrent uncached analyses. |
| `VIDEOGRAB_ANALYSIS_TIMEOUT_SECONDS` | `45` | Metadata subprocess deadline. |
| `VIDEOGRAB_JOB_TIMEOUT_SECONDS` | `300` | Deadline for processing and a separate deadline for each file transfer. |
| `VIDEOGRAB_RETENTION_SECONDS` | `600` | How long a verified file can be saved. A successful transfer removes it sooner. |
| `VIDEOGRAB_METADATA_TTL_SECONDS` | `600` | Cache lifetime for analyzed metadata. |
| `VIDEOGRAB_TEMP_BUDGET_BYTES` | `750000000` | Budget for all temporary inputs and outputs. Keep this at least twice the per-file cap. |
| `VIDEOGRAB_BANDWIDTH_BYTES_PER_DAY` | `150000000` | Rolling 24-hour cap for outbound file delivery from one running process. Zero disables this app quota. |
| `VIDEOGRAB_REQUEST_BODY_BYTES` | `4096` | Maximum JSON POST size, including chunked bodies. |
| `VIDEOGRAB_TEMP_DIR` | `/tmp/videograb` | Dedicated private directory owned by the service. Docker and Render use `/var/tmp/videograb`. |
| `VIDEOGRAB_DENO_PATH` | `deno` | Deno executable name or path. |
| `VIDEOGRAB_WEB_DIR` | `frontend/dist` | Compiled frontend directory. |
| `VIDEOGRAB_PUBLIC_URL` | Unset | Public HTTPS origin for canonical metadata and sitemap. Falls back to Render’s provided public URL. |
| `VIDEOGRAB_TRUST_RENDER_INGRESS` | `false` | Trust Render’s Cloudflare client IP header and require HTTPS cookies. Enable only behind public Render ingress. |
| `VIDEOGRAB_PROXY_URL` | Unset | Outbound proxy for all YouTube traffic: `http://`, `socks5://` or `socks5h://`, with optional `user:pass@`. Treated as a secret and never logged. See [If YouTube blocks the server](#if-youtube-blocks-the-server). |

## API

All endpoints are under `/api/v1`. Job creation returns the job ID and access token. Pass `Authorization: Bearer <token>` to job endpoints. The file endpoint also accepts the browser’s scoped HttpOnly cookie.

| Method and path | Purpose |
| --- | --- |
| `GET /health` | Check readiness and media dependencies. |
| `GET /limits` | Read the limits shown in the UI. |
| `POST /analyze` | Analyze a single video using `{"url":"https://youtu.be/VIDEO_ID"}`. |
| `POST /download` | Queue MP4 with `{"video_id":"VIDEO_ID","quality":1080}` or M4A with `{"video_id":"VIDEO_ID","quality":"audio"}`. |
| `GET /jobs/{job_id}` | Read the current job state. |
| `GET /jobs/{job_id}/events` | Subscribe to server-sent progress events. |
| `HEAD /jobs/{job_id}/file` | Check file availability and response headers. |
| `GET /jobs/{job_id}/file` | Stream the verified MP4 or M4A. |
| `DELETE /jobs/{job_id}` | Cancel a job and release its resources. |

Errors use the shape `{"error":{"code":"…","message":"…"}}`.

## Testing

With the native environment set up, install the development dependencies and run the suites.

```sh
. .venv/bin/activate
python -m pip install -r backend/requirements.txt -r backend/requirements-dev.txt
python -m pytest backend/tests
npm test --prefix frontend
npm run build --prefix frontend
(cd frontend && npx playwright install chromium)
npm run e2e --prefix frontend
```

[GitHub Actions](.github/workflows/ci.yml) runs the test suites, dependency audits, and Docker smoke checks. Browser tests download generated media and verify a genuine 1920 × 1080 MP4 with audio. Live YouTube retrieval and Render deployment remain unverified.

### Local validation on December 1, 2026

| Check | Result |
| --- | --- |
| Pytest | 56 tests passed |
| Vitest | 13 tests passed |
| Playwright Chromium | 4 tests passed |
| npm audit and pip-audit | Zero known vulnerabilities reported |
| Docker | Built and ran at 512 MB and 0.1 CPU as UID 10001, served the frontend and health check on a custom port, verified a generated 1080p MP4 with AAC, and shut down cleanly |
| Render Blueprint | Validated against Render’s published JSON schema |
| Lighthouse 12.8.2, local mobile audit | Performance 95, accessibility 100, best practices 100, SEO 100 |

## Project layout

| Path | Purpose |
| --- | --- |
| [`frontend/src/`](frontend/src/) | React UI, API client, and job updates |
| [`frontend/tests/e2e/`](frontend/tests/e2e/) | Playwright browser tests |
| [`backend/app/`](backend/app/) | FastAPI, network validation, job queue, and media processing |
| [`backend/tests/`](backend/tests/) | Pytest, generated media, and test server |
| [`Dockerfile`](Dockerfile) and [`docker-compose.yml`](docker-compose.yml) | Production container and local orchestration |
| [`render.yaml`](render.yaml) | Render Free deployment blueprint |

VideoGrab operates independently of YouTube and Google.
