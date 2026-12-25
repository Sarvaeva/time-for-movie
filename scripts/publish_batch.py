"""Validate all three frames for each approved post before sending anything.

A persisted reservation precedes each Telegram call. An interrupted/ambiguous
call is never retried automatically: reconcile it against Telegram first.
"""
import argparse
import hashlib
import html
import io
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
QUEUE = ROOT / "batch/queue.json"
RELEASE = ROOT / "batch/release.json"
STATE = ROOT / "batch/state.json"
MAX_IMAGE = 20 * 1024 * 1024

def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))

def digest(data):
    return hashlib.sha256(data).hexdigest()

def public_https(url):
    parsed = urlparse(url)
    return parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username and not parsed.password

def load_queue():
    queue = read_json(QUEUE)
    posts = queue["posts"]
    ids = [p["id"] for p in posts]
    if len(posts) != 10 or len(set(ids)) != 10:
        raise ValueError("Expected exactly ten unique approved cards")
    for p in posts:
        visible = html.unescape(re.sub(r"</?b>", "", p["body"]))
        if not visible.strip() or len(visible.encode("utf-16-le")) // 2 > 4096:
            raise ValueError("Invalid text length: " + p["id"])
        if re.search(r"<[^>]*>", re.sub(r"</?b>", "", p["body"])):
            raise ValueError("Unsupported HTML")
        if p["body"].count("<b>") != p["body"].count("</b>"):
            raise ValueError("Unbalanced HTML")
        if len(p["images"]) != 3 or len({i["url"] for i in p["images"]}) != 3:
            raise ValueError("Exactly three distinct URLs required: " + p["id"])
        for image in p["images"]:
            if not public_https(image["url"]) or not public_https(image["source"]):
                raise ValueError("Expected HTTPS media and provenance links")
    return queue

def to_jpeg(data):
    with Image.open(io.BytesIO(data)) as probe:
        probe.verify()
    with Image.open(io.BytesIO(data)) as original:
        if getattr(original, "is_animated", False):
            raise ValueError("Animated image, not a still")
        img = ImageOps.exif_transpose(original).convert("RGB")
        w, h = img.size
        if min(w, h) < 160 or max(w, h) / min(w, h) > 20:
            raise ValueError("Invalid image dimensions")
        img.thumbnail((1920, 1920), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        img.save(out, "JPEG", quality=94, optimize=True)
        return out.getvalue(), img.size

def fetch_image(image):
    for attempt in range(3):
        req = Request(image["url"], headers={"User-Agent":"TimeForMovie editorial image verification/1.0", "Accept":"image/*" if attempt == 0 else "*/*","Referer":image["source"]})
        try:
            with urlopen(req, timeout=25) as response:
                if not public_https(response.geturl()):
                    raise ValueError("Non-HTTPS redirect")
                raw = response.read(MAX_IMAGE + 1)
            break
        except HTTPError as exc:
            if attempt == 2 or exc.code not in (408, 415, 429, 500, 502, 503, 504):
                raise
            time.sleep(3 * (attempt + 1))
        except (URLError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))

    if len(raw) > MAX_IMAGE:
        raise ValueError("Image is too large")
    jpeg, size = to_jpeg(raw)
    return jpeg, size, digest(raw)

def validate(queue):
    data, manifest, errors = {}, {}, []
    for p in queue["posts"]:
        media, hashes = [], []
        for n, image in enumerate(p["images"], 1):
            try:
                jpeg, size, sha = fetch_image(image)
                media.append(jpeg)
                hashes.append(sha)
                print(f"FRAME_OK {p['id']} {n} {size[0]}x{size[1]} {sha}", flush=True)
            except Exception as exc:
                errors.append((p["id"], n))
                print(f"FRAME_FAILED {p['id']} {n} {type(exc).__name__}: {str(exc)[:200]}", flush=True)
        if len(hashes) == 3 and len(set(hashes)) != 3:
            errors.append((p["id"], "duplicate image"))
        data[p["id"]], manifest[p["id"]] = media, hashes
    print(f"PREFLIGHT {sum(map(len,manifest.values()))}/30", flush=True)
    if errors:
        raise SystemExit("Preflight failed; no Telegram requests made.")
    return data, manifest

def git(*args):
    subprocess.run(["git", *args], cwd=ROOT, check=True, stdout=subprocess.DEVNULL)

def persist(state):
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    git("add", str(STATE.relative_to(ROOT)))
    git("commit", "-m", "Record batch delivery checkpoint")
    for n in range(3):
        try:
            git("push", "origin", "HEAD:main")
            return
        except subprocess.CalledProcessError:
            if n == 2:
                raise
            git("pull", "--rebase", "origin", "main")
    raise RuntimeError("Checkpoint not persisted")

def api(method, *, data, files=None):
    import requests
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    # Never print the URL, token, raw payload, or exception containing the URL.
    for attempt in range(4):
        try:
            response = requests.post(f"https://api.telegram.org/bot{token}/{method}",
                                     data=data, files=files, timeout=(10, 90))
            result = response.json()
        except (requests.RequestException, ValueError):
            raise RuntimeError(f"{method}: ambiguous connection/response; manual reconciliation required") from None
        if response.ok and result.get("ok"):
            return result["result"]
        # A structured Telegram flood-limit rejection is not a delivery.
        # Never retry transport failures, HTTP 5xx, or ambiguous responses.
        if (response.status_code == 429 and result.get("ok") is False
                and result.get("error_code") == 429 and attempt < 3):
            delay = result.get("parameters", {}).get("retry_after", 60)
            if not isinstance(delay, int) or not 1 <= delay <= 180:
                raise RuntimeError(f"{method}: invalid retry_after; manual reconciliation required")
            print(f"RATE_LIMIT {method}; waiting {delay + 2}s", flush=True)
            time.sleep(delay + 2)
            continue
        raise RuntimeError(f"{method}: Telegram rejected the request (HTTP {response.status_code}); reconcile before retry")


def caption(post):
    lines = [f"<b>{html.escape(post['title'])}</b> — кадры к разбору.", "Источники изображений:"]
    for n, image in enumerate(post["images"], 1):
        source = html.escape(image["source"], quote=True)
        lines.append(f'<a href="{source}">Кадр {n}</a>')
    return "\n".join(lines)

def media_payload(post, images):
    refs = []
    files = {}
    for n, (image, photo) in enumerate(zip(post["images"], images), 1):
        key = f"frame{n}"
        item = {"type":"photo", "media":f"attach://{key}"}
        if n == 1:
            item.update(caption=caption(post), parse_mode="HTML")
        if image.get("spoiler"):
            item["has_spoiler"] = True
        refs.append(item)
        files[key] = (f"{key}.jpg", photo, "image/jpeg")
    return refs, files

def link(message):
    chat = message.get("chat", {})
    username = chat.get("username")
    mid = message["message_id"]
    if username and re.fullmatch(r"[A-Za-z0-9_]+", username):
        return f"https://t.me/{username}/{mid}"
    # Never expose a private/numeric channel ID in a public repository.
    return None

def publish(queue, data, manifest):
    release = read_json(RELEASE)
    if release.get("queue_sha256") != digest(QUEUE.read_bytes()) or release.get("frame_hashes") != manifest:
        raise SystemExit("Release does not match validated queue and exact source bytes; no sends")
    if not os.environ.get("TELEGRAM_BOT_TOKEN") or not os.environ.get("TELEGRAM_CHANNEL_ID"):
        raise SystemExit("Missing Telegram secrets")
    state = read_json(STATE) if STATE.exists() else {"batches":{}}
    batch = state["batches"].setdefault(queue["batch_id"], {})
    # Stop on any unresolved reservation, including previous runs. Do not silently retry.
    for entry in batch.values():
        if any(entry.get(phase, {}).get("status") == "reserved" for phase in ("album", "text")):
            raise SystemExit("Unresolved reservation; manual reconciliation required. No sends.")
    git("config", "user.name", "github-actions[bot]")
    git("config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    channel = os.environ["TELEGRAM_CHANNEL_ID"]
    for post in queue["posts"]:
        pid = post["id"]
        item = batch.setdefault(pid, {})
        if item.get("album", {}).get("status") != "sent":
            item["album"] = {"status":"reserved"}
            persist(state)
            refs, files = media_payload(post, data[pid])
            result = api("sendMediaGroup", data={"chat_id":channel,"media":json.dumps(refs,ensure_ascii=False)}, files=files)
            if len(result) != 3:
                raise RuntimeError("Unexpected album response: reconcile")
            item["album"] = {"status":"sent","message_ids":[m["message_id"] for m in result]}
            persist(state)
            time.sleep(2)
        if item.get("text", {}).get("status") != "sent":
            item["text"] = {"status":"reserved"}
            persist(state)
            result = api("sendMessage", data={"chat_id":channel,"text":post["body"],"parse_mode":"HTML",
                         "reply_parameters":json.dumps({"message_id":item["album"]["message_ids"][0]})})
            item["text"] = {"status":"sent","message_id":result["message_id"],"url":link(result),"date":result.get("date")}
            persist(state)
            time.sleep(16)
        print(f"POST_CONFIRMED {pid} album={item['album']['message_ids']} text={item['text']['message_id']}", flush=True)
    print("BATCH_COMPLETE 10/10", flush=True)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["schema","check","publish"], default="check")
    args = parser.parse_args()
    queue = load_queue()
    print("QUEUE_SHA256", digest(QUEUE.read_bytes()), flush=True)
    if args.mode == "schema":
        print("SCHEMA_OK 10/10; 30 source links")
        return
    data, manifest = validate(queue)
    print("MANIFEST_JSON " + json.dumps(manifest, separators=(",", ":")), flush=True)
    if args.mode == "publish":
        publish(queue, data, manifest)
    else:
        print("DRY_RUN_COMPLETE — no Telegram requests made", flush=True)

if __name__ == "__main__":
    main()
