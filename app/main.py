"""
RapidSOS brand toolkit server (Rapid Build).

Serves the static toolkit and one API: POST /api/review, which posts a creative and a
message to the review Slack channel for the signed-in employee. Nothing is stored:
the file is held in memory only long enough to hand it to Slack.

Environment (set on the Rapid Build service, never in this repo):
  LINK_*, SLACK_CHANNEL_ID   filled into index.html placeholders at startup
  SLACK_BOT_TOKEN            Slack app bot token (mark as secret). Without it, review
                             posting is off and the page falls back to manual steps.
  SLACK_CHANNEL_NAME         display name of the channel (default discuss-creative-requests)
  OIDC_ISSUER                Okta issuer (default https://rapidsos.okta.com/oauth2/default)
  REVIEW_MAX_MB              upload cap in MB (default 20)
  REQUIRE_SIGNIN             "false" only for local testing
  SLACK_API_BASE             override for testing (default https://slack.com/api)
  FEEDBACK_SLACK_USER        Slack user ID that receives Feedback flags as a DM from the app
                             (uses the same bot token; no extra Slack permission needed)
"""
import os, re, time, html
from pathlib import Path

import httpx
from fastapi import Body, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

SITE = Path(os.getenv("SITE_DIR", "/srv/site"))
ISSUER = os.getenv("OIDC_ISSUER", "https://rapidsos.okta.com/oauth2/default").rstrip("/")
SLACK_API = os.getenv("SLACK_API_BASE", "https://slack.com/api").rstrip("/")
MAX_BYTES = int(float(os.getenv("REVIEW_MAX_MB", "20")) * 1024 * 1024)
REQUIRE_SIGNIN = os.getenv("REQUIRE_SIGNIN", "true").lower() != "false"
CHANNEL_NAME = os.getenv("SLACK_CHANNEL_NAME", "discuss-creative-requests").lstrip("#")

ALLOWED_EXT = {"png", "jpg", "jpeg", "gif", "webp", "pdf", "ppt", "pptx", "key", "mp4", "mov"}
RATE_LIMIT, RATE_WINDOW = 6, 600          # posts per person per 10 minutes
MAX_MESSAGE = 2000

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


# ---------- static site with link placeholders filled from env ----------
PLACEHOLDER = re.compile(r"\$\{(LINK_[A-Z0-9_]+|SLACK_CHANNEL_ID)\}")

def render_index() -> bytes:
    src = (SITE / "index.html").read_text(encoding="utf-8")
    missing = sorted({m for m in PLACEHOLDER.findall(src) if not os.getenv(m)})
    if missing:
        print("render-links: not set (links will be empty):", " ".join(missing), flush=True)
    return PLACEHOLDER.sub(lambda m: os.getenv(m.group(1), ""), src).encode("utf-8")

INDEX = render_index()
NO_CACHE = {"Cache-Control": "no-cache"}

@app.get("/healthz", include_in_schema=False)
def healthz():
    return PlainTextResponse("ok\n")

@app.get("/", include_in_schema=False)
@app.get("/index.html", include_in_schema=False)
def index():
    return HTMLResponse(INDEX, headers=NO_CACHE)

app.mount("/images", StaticFiles(directory=SITE / "images"), name="images")


# ---------- identity (forwarded by Rapid Build's sign-in gateway) ----------
_who_cache: dict[str, tuple[float, dict]] = {}

async def who_is(authorization: str) -> dict | None:
    if not authorization.startswith("Bearer "):
        return None
    hit = _who_cache.get(authorization)
    if hit and hit[0] > time.time():
        return hit[1]
    try:
        async with httpx.AsyncClient(timeout=6) as c:
            r = await c.get(f"{ISSUER}/v1/userinfo", headers={"Authorization": authorization})
    except httpx.RequestError:
        raise HTTPException(503, "Sign-in check is unavailable right now. Try again in a moment.")
    if r.status_code == 401:
        raise HTTPException(401, "Your sign-in expired. Reload the page and try again.")
    if r.status_code == 429:
        raise HTTPException(503, "Sign-in check is busy. Try again in a moment.")
    r.raise_for_status()
    info = r.json()
    user = {"email": info.get("email", ""), "name": info.get("name") or info.get("email", "")}
    _who_cache[authorization] = (time.time() + 300, user)
    return user


# ---------- rate limit ----------
_recent: dict[str, list[float]] = {}

def check_rate(key: str, what: str = "reviews"):
    now = time.time()
    hits = [t for t in _recent.get(key, []) if now - t < RATE_WINDOW]
    if len(hits) >= RATE_LIMIT:
        raise HTTPException(429, f"That's a lot of {what} in a short time. Wait a few minutes and try again.")
    hits.append(now)
    _recent[key] = hits


# ---------- Slack ----------
def slack_token() -> str:
    return os.getenv("SLACK_BOT_TOKEN", "").strip()

def channel_id() -> str:
    return os.getenv("SLACK_CHANNEL_ID", "").strip()

def feedback_user() -> str:
    return os.getenv("FEEDBACK_SLACK_USER", "").strip()

def escape_slack(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def to_slack_text(message: str) -> str:
    # Escape everything Slack treats as markup, then allow exactly one mention: @here.
    text = message.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"(?<![\w@])@here\b", "<!here>", text)

class SlackError(Exception):
    def __init__(self, code: str):
        super().__init__(code); self.code = code

async def slack_call(c: httpx.AsyncClient, method: str, *, data=None, json=None, params=None) -> dict:
    r = await c.post(f"{SLACK_API}/{method}", headers={"Authorization": f"Bearer {slack_token()}"},
                     data=data, json=json, params=params)
    body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {"ok": False, "error": f"http_{r.status_code}"}
    if not body.get("ok"):
        raise SlackError(body.get("error", "unknown_error"))
    return body

async def slack_mention(c: httpx.AsyncClient, email: str, fallback: str) -> str:
    if email:
        try:
            u = await slack_call(c, "users.lookupByEmail", data={"email": email})
            return f"<@{u['user']['id']}>"
        except SlackError:
            pass  # missing users:read.email scope or no match: use the name
    return fallback

SLACK_ERRORS = {
    "not_in_channel": (409, "The Brand Toolkit Slack app hasn't been added to the channel yet."),
    "channel_not_found": (409, "The review channel couldn't be found."),
    "invalid_auth": (503, "Slack isn't connected right now."),
    "not_authed": (503, "Slack isn't connected right now."),
    "token_revoked": (503, "Slack isn't connected right now."),
    "account_inactive": (503, "Slack isn't connected right now."),
    "missing_scope": (503, "The Slack app is missing a permission."),
    "ratelimited": (429, "Slack is busy. Try again in a minute."),
}


@app.get("/api/review/config")
def review_config():
    return JSONResponse({"enabled": bool(slack_token() and channel_id()),
                         "channel": f"#{CHANNEL_NAME}", "max_mb": MAX_BYTES // (1024 * 1024),
                         "feedback": bool(slack_token() and feedback_user())},
                        headers=NO_CACHE)


FEEDBACK_TYPES = {"bug": "Bug", "idea": "Idea", "content": "Content fix"}
MAX_PAGE = 60

@app.post("/api/feedback")
async def post_feedback(payload: dict = Body(...), authorization: str = Header("")):
    if not (slack_token() and feedback_user()):
        raise HTTPException(503, "Feedback isn't set up yet.")

    user = await who_is(authorization)
    if REQUIRE_SIGNIN and not user:
        raise HTTPException(401, "Please sign in through the toolkit page and try again.")
    user = user or {"email": "", "name": "someone"}

    kind = FEEDBACK_TYPES.get(str(payload.get("type", "")).lower())
    if not kind:
        raise HTTPException(400, "Pick a type: bug, idea or content fix.")
    message = str(payload.get("message", "")).strip()[:MAX_MESSAGE]
    if not message:
        raise HTTPException(400, "Write a short note first.")
    page = re.sub(r"[^\w ·&'’,.-]", "", str(payload.get("page", "")))[:MAX_PAGE].strip() or "Unknown page"
    check_rate("feedback:" + (user["email"] or "anonymous"), "feedback")

    quoted = "\n".join("> " + line for line in escape_slack(message).splitlines() or [""])
    try:
        async with httpx.AsyncClient(timeout=20) as c:
            who = await slack_mention(c, user["email"], escape_slack(user["name"]))
            text = (f":triangular_flag_on_post: *Brand Toolkit feedback* · {kind}\n{quoted}\n"
                    f"_From {who} on {escape_slack(page)}_")
            await slack_call(c, "chat.postMessage", json={
                "channel": feedback_user(), "text": text,
                "unfurl_links": False, "unfurl_media": False})
    except SlackError as e:
        status, msg = SLACK_ERRORS.get(e.code, (502, "Slack didn't accept the message."))
        print(f"feedback: slack error {e.code} for {user['email'] or 'anonymous'}", flush=True)
        raise HTTPException(status, msg)
    except httpx.RequestError:
        raise HTTPException(502, "Couldn't reach Slack. Try again in a moment.")

    print(f"feedback: sent {kind} for {user['email'] or 'anonymous'}", flush=True)
    return {"ok": True}


@app.post("/api/review")
async def post_review(file: UploadFile = File(...), message: str = Form(""),
                      authorization: str = Header("")):
    if not (slack_token() and channel_id()):
        raise HTTPException(503, "Sending to Slack isn't set up yet.")

    user = await who_is(authorization)
    if REQUIRE_SIGNIN and not user:
        raise HTTPException(401, "Please sign in through the toolkit page and try again.")
    user = user or {"email": "", "name": "someone"}
    check_rate(user["email"] or "anonymous")

    name = Path(file.filename or "creative").name[:120] or "creative"
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ALLOWED_EXT:
        raise HTTPException(415, "That file type isn't supported. Use an image, PDF, deck or video.")

    parts, size = [], 0
    while chunk := await file.read(1024 * 1024):
        size += len(chunk)
        if size > MAX_BYTES:
            raise HTTPException(413, f"That file is over {MAX_BYTES // (1024 * 1024)} MB. Share a smaller version or a link instead.")
        parts.append(chunk)
    await file.close()
    if not size:
        raise HTTPException(400, "The file is empty.")
    data = b"".join(parts); parts.clear()     # one copy in memory, released when the request ends

    message = (message or "").strip()[:MAX_MESSAGE] or \
        "Hello @here, I have created this asset and am looking for a second set of eyes review. Thank you!"

    try:
        async with httpx.AsyncClient(timeout=45) as c:
            who = await slack_mention(c, user["email"], user["name"])
            comment = f"{to_slack_text(message)}\n_Sent by {who} via the Brand Toolkit_"
            up = await slack_call(c, "files.getUploadURLExternal", data={"filename": name, "length": str(len(data))})
            put = await c.post(up["upload_url"], content=data)
            if put.status_code >= 300:
                raise SlackError(f"upload_http_{put.status_code}")
            await slack_call(c, "files.completeUploadExternal", json={
                "files": [{"id": up["file_id"], "title": name}],
                "channel_id": channel_id(), "initial_comment": comment})
    except SlackError as e:
        status, text = SLACK_ERRORS.get(e.code, (502, "Slack didn't accept the post."))
        print(f"review: slack error {e.code} for {user['email'] or 'anonymous'}", flush=True)
        raise HTTPException(status, text)
    except httpx.RequestError:
        raise HTTPException(502, "Couldn't reach Slack. Try again in a moment.")
    finally:
        data = b""

    print(f"review: posted {ext} ({len(name)} char name) for {user['email'] or 'anonymous'}", flush=True)
    return {"ok": True, "channel": f"#{CHANNEL_NAME}"}


@app.get("/{path:path}", include_in_schema=False)
def spa_fallback(path: str):
    if path.startswith("api/"):
        raise HTTPException(404)
    return HTMLResponse(INDEX, headers=NO_CACHE)
