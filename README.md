# RapidSOS brand toolkit (site)

Internal self-serve reference for the RapidSOS brand: templates and examples, a size finder, brand basics and Gutcheck, AI skills, and Creative review.

**Live at https://brand.hub.rapidsos.com.** Any RapidSOS employee can open it from anywhere (no VPN needed) after signing in with Okta. Anyone without a RapidSOS sign-in only sees the Okta login page.

Owner: Christian, Creative (Video & Design)

## How this repo is set up

This repo is public so Rapid Build can build it, so **no internal links live here**. `index.html` uses placeholders such as `${LINK_GUIDELINES}`. When the container starts, `docker/40-render-links.sh` fills them in from environment variables set on the Rapid Build service (**Variables** tab of `brand-toolkit-v1`). Unset variables become empty links, and the container log lists which ones are missing.

| Variable | What it points to |
|---|---|
| `LINK_GUIDELINES` | Brand Guidelines PDF |
| `LINK_HUB` | Brand Resource Hub |
| `LINK_LOGOS` | Logo folder |
| `LINK_SOCIAL_PROFILES` | Social profile assets folder |
| `LINK_READY_BADGE` | RapidSOS Ready badge folder |
| `LINK_FORM_REQUEST` | Creative request form |
| `LINK_FORM_WEBFIX` | Website fixes and bugs form |
| `LINK_STUDIO_BOARD` | Creative Studio board |
| `LINK_PROCESS` | How to submit creative requests |
| `LINK_SLACK` | Review / follow-up Slack channel |
| `SLACK_CHANNEL_ID` | Same channel's ID (Claude-hosted draft feature only) |
| `LINK_BEACON` | Beacon skills home |
| `LINK_BEACON_ITEMS` | Beacon skill page prefix (ends with `/items/`) |
| `LINK_BEACON_GUTCHECK` | Brand gutcheck skill |
| `LINK_GEMINI_GEM` | Brand positioning gem |
| `LINK_MESSAGING` | Messaging framework |
| `LINK_CLAIMS` | Approved Claims spreadsheet |
| `LINK_CONTENT_TEMPLATE` | Content Submission Template |

To change a link, edit the variable in Rapid Build and save (the service redeploys on its own). No code change needed.

## Files

- `index.html`: the whole app (content block at the top of the script, marked CONTENT)
- `images/`: example creative and logo lockups
- `Dockerfile`, `nginx/`, `docker/`: serve the site on `PORT` (8080) with a `/healthz` check

## Access and hosting

- Rapid Build service `brand-toolkit-v1`, **Brand Toolkit V1** workspace, production environment.
- Address: the custom domain `brand.hub.rapidsos.com`. `hub.rapidsos.com` is a public-tier domain, so the site is reachable off VPN, and Rapid Build requires sign-in on it (app auth can't be turned off while the domain is attached).
- Removing the custom domain sends the service back to its generated `*.rapidsos.build` address, VPN-only.

## Deploy

Push to `main`, then **Redeploy** `brand-toolkit-v1` in Rapid Build. Link changes don't need a deploy: edit the variable and save.
