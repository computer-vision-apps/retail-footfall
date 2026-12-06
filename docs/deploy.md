# Putting the public demo online

The repository builds one container image that runs Retail Footfall in **demo mode**. That is the only mode that
listens on a public address. In demo mode:

- live cameras are switched off;
- **uploads are off.** Visitors can only count the built-in sample clips. Set `FOOTFALL_DEMO_UPLOADS=1` to allow
  uploads of up to 50 MB and 1 minute, deleted after 30 minutes;
- every browser gets its own random visitor cookie (`__Host-footfall_visitor` over HTTPS: HttpOnly, Secure,
  SameSite=Strict), and the app only lists, plays back, exports, corrects or deletes the uploads, sources and runs
  made with that cookie. Anyone else's id answers the same way as an id that does not exist. Clearing cookies
  abandons your runs; they are deleted after 30 minutes anyway;
- sources and runs are deleted 30 minutes after they were made, and the database lives in memory-backed `/tmp`,
  so nothing survives a restart;
- each visitor (by IP address) may upload or start 6 runs per 10 minutes, and at most 2 runs count at once
  (both answers are `429 Too Many Requests` with a `Retry-After` header, sent before any video is read);
- every run stops after 10 minutes, whether it has finished or not;
- every page shows "Public demo: do not upload private video";
- the image includes the YOLOX-s weights, the synthetic sample clips and four licensed 720p Pexels clips, each
  checked against its SHA-256 while the image is built. MOT17 is never included.

There is no login, so do not put anything private behind it.

## What it needs

Measured on an AMD Ryzen 7 7840HS limited to 4 of its 16 cores, with other programs using 53–57% of the CPU
([docs/evaluation.md](evaluation.md#speed)): the person detector took a median 162 ms per 720p frame with 4 threads.
The image limits it to 2 threads per run and allows 2 runs at once. The same detector limited to 2 cores took 319 ms
on a machine that was 61–70% busy, which is a contended figure, not what a dedicated 2-CPU server would do; that
was not measured.

| | Minimum | Comfortable |
| --- | --- | --- |
| CPU | 2 vCPU (one run at a time feels slow) | 4 vCPU |
| Memory | 2 GB | 4 GB |
| Disk | 3 GB (the image is 1.04 GB, plus Docker) | 10 GB |
| Network | A public IPv4 address and ports 80 and 443 | |

Measured with the local check below (2026-11-30, container limited to 2 CPUs and 2 GB): counting the 20-second
720p Pexels door clip with the person detector, every frame, took 119 seconds, and the container used about
260 MB of memory while doing it. Other programs were using part of the CPU at the time.

## Option A: a small Linux server with Docker Compose and Caddy (recommended)

Any VPS with Docker works. Caddy, in the same compose file, gets an HTTPS certificate from Let's Encrypt and
forwards requests to the app.

1. Point a DNS record (for example `footfall.example.com`) at the server's public IP address.
2. On the server, install Docker Engine with the Compose plugin, then:

   ```bash
   git clone https://github.com/computer-vision-apps/retail-footfall.git
   cd retail-footfall
   git checkout 5e525eef4c7e72f55b9d5f1620b629a90bc62dbd
   export DEMO_DOMAIN=footfall.example.com
   export DEMO_ORIGIN=https://footfall.example.com
   docker compose --profile https up -d --build
   ```

3. Open `https://footfall.example.com`. The first visit can take a minute while Caddy gets the certificate.
4. Check it: `docker compose ps` should show the app as `healthy`, and
   `curl -sI https://footfall.example.com/health/live` should answer `200` with a
   `strict-transport-security` header.

The commit above is the reviewed revision with the per-visitor isolation described at the top of this page. The
default branch (`main`) does not have it yet: on `main`, every visitor can list every other visitor's sessions. Do not
deploy from `main` until the isolation work has been merged there.

To update: `git fetch origin && git checkout <reviewed commit> && docker compose --profile https up -d --build`. To stop:
`docker compose --profile https down`. To roll back, check out the previous reviewed commit and run the same `up`
command. Nothing is stored between versions, so there is no data to migrate.

The app container's port is bound to `127.0.0.1` only. The internet reaches it through Caddy, which has a fixed
address (`172.28.0.2`) on the compose network. The app believes the `X-Forwarded-For` header only from that address,
so a visitor cannot get around the rate limit by sending a fake header.

## Option B: Hugging Face Spaces (Docker)

A Docker Space runs the same image without a server of your own. Check the current hardware and pricing when you
deploy: free CPU Spaces have existed, but community reports in 2026 say they may need a paid plan or sleep when idle.

1. Create a new Space, choose **Docker** as the SDK and **Blank** as the template.
2. Add this repository's files to the Space (push them to the Space's Git repository).
3. In the Space's `README.md` front matter, set the port the app listens on:

   ```yaml
   ---
   title: Retail Footfall
   sdk: docker
   app_port: 8010
   ---
   ```

4. Under **Settings → Variables**, add `FOOTFALL_PUBLIC_ORIGIN` = `https://<your-space>.hf.space`.
5. Leave `FOOTFALL_TRUSTED_PROXIES` unset. Each visitor is then identified by the address Hugging Face's proxy
   connects from, so the per-visitor limit becomes one shared limit. That is safe, but stricter.

Not tested: Hugging Face's own proxy headers and whether Spaces allow the image's `HEALTHCHECK`.

## Check the image on your own computer first

```bash
docker build -t retail-footfall:demo .
docker run --rm -p 127.0.0.1:8010:8010 -e FOOTFALL_PUBLIC_ORIGIN=http://localhost:8010 \
  --read-only --tmpfs /tmp:size=512m --cap-drop ALL retail-footfall:demo
```

Then open <http://localhost:8010>. The demo banner should be at the top, the clip list should include the Pexels
clips, and the Calibration page should not offer a camera.
