import os
import json
import random
import secrets
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

import requests
from flask import Flask, abort, jsonify, redirect, render_template, request, session, url_for, Response

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or os.urandom(32)
CONFIG_PATH = Path(os.environ.get("JUSTPICK_CONFIG_DIR", "./data")) / "settings.json"
TTL = int(os.environ.get("LIBRARY_CACHE_SECONDS", "1800"))
cache = {"items": [], "time": 0}


def load_settings():
    if CONFIG_PATH.exists():
        with CONFIG_PATH.open(encoding="utf-8") as file:
            return json.load(file)
    return {"url": os.environ.get("JELLYFIN_URL", "").rstrip("/"), "token": os.environ.get("JELLYFIN_API_KEY", ""), "user": os.environ.get("JELLYFIN_USER_ID", "")}


def jellyfin(path, params=None, settings=None):
    settings = settings if settings is not None else load_settings()
    if not all(settings.get(k) for k in ("url", "token")):
        raise ValueError("Open Settings to connect Jellyfin.")
    response = requests.get(settings["url"] + path, params=params, headers={"Authorization": f'MediaBrowser Token="{settings["token"]}"'}, timeout=15, allow_redirects=False)
    response.raise_for_status()
    if 300 <= response.status_code < 400:
        raise ValueError("Jellyfin returned a redirect. Check the server URL.")
    return response


def library(force=False):
    if force or not cache["time"] or time.time() - cache["time"] >= TTL:
        items = []
        while True:
            user = load_settings().get("user", "")
            data = jellyfin(f"/Users/{user}/Items", {"Recursive": "true", "IncludeItemTypes": "Movie,Series,Episode", "Fields": "Overview,Genres,CommunityRating,ProductionYear", "StartIndex": len(items), "Limit": 500}).json()
            page = data["Items"]
            items.extend(page)
            if not page or len(items) >= data.get("TotalRecordCount", len(items)):
                break
        cache.update(items=items, time=time.time())
    return cache["items"]


@app.post("/settings/users")
def settings_users():
    if not session.get("settings_csrf") or not secrets.compare_digest(session["settings_csrf"], request.form.get("csrf", "")):
        abort(400)
    current = load_settings()
    url = request.form.get("url", "").strip().rstrip("/")
    token = request.form.get("token", "").strip() or (current.get("token", "") if url == current.get("url", "").rstrip("/") else "")
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or not token:
            return jsonify(error="Enter a valid server URL and API key."), 400
        data = jellyfin("/Users", settings={"url": url, "token": token}).json()
        if not isinstance(data, list):
            raise ValueError("Unexpected response")
        users = [{"id": user["Id"], "name": user["Name"]} for user in data if isinstance(user, dict) and isinstance(user.get("Id"), str) and isinstance(user.get("Name"), str)]
        if not users:
            return jsonify(error="No users were returned by Jellyfin."), 404
        return jsonify(users=users)
    except (requests.RequestException, ValueError, TypeError):
        return jsonify(error="Could not load users. Check the URL and API key."), 400


@app.route("/settings", methods=["GET", "POST"])
def settings():
    current = load_settings()
    error = None
    if request.method == "POST":
        if not secrets.compare_digest(session.get("settings_csrf", ""), request.form.get("csrf", "")) or not session.get("settings_csrf"):
            abort(400)
        candidate_url = request.form.get("url", "").strip().rstrip("/")
        candidate = {"url": candidate_url, "user": request.form.get("user", "").strip(), "token": request.form.get("token", "").strip() or (current.get("token", "") if candidate_url == current.get("url", "").rstrip("/") else "")}
        parsed = urlsplit(candidate["url"])
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            error = "Enter a valid HTTP or HTTPS Jellyfin URL."
        elif not candidate["user"] or not candidate["token"] or not all(c in "0123456789abcdefABCDEF-" for c in candidate["user"]):
            error = "Enter a valid Jellyfin user ID and API key."
        else:
            try:
                result = jellyfin(f'/Users/{candidate["user"]}/Items', {"Recursive": "true", "IncludeItemTypes": "Movie,Series", "Limit": 1}, candidate).json()
                if not isinstance(result.get("Items"), list):
                    raise ValueError("Unexpected Jellyfin response.")
                CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
                fd, temp_path = tempfile.mkstemp(dir=CONFIG_PATH.parent, prefix=".settings-")
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as file:
                        json.dump(candidate, file)
                    os.replace(temp_path, CONFIG_PATH)
                finally:
                    if os.path.exists(temp_path):
                        os.unlink(temp_path)
                cache.update(items=[], time=0)
                session.clear()
                return redirect(url_for("index"))
            except (requests.RequestException, ValueError, OSError) as exc:
                app.logger.warning("Could not save Jellyfin settings: %s", type(exc).__name__)
                error = "Could not connect or save settings. Check the URL, user ID, API key, and data directory permissions."
        current = {**current, "url": candidate["url"], "user": candidate["user"]}
    session.setdefault("settings_csrf", secrets.token_urlsafe(32))
    return render_template("settings.html", settings=current, error=error, csrf=session["settings_csrf"])


@app.route("/", methods=["GET", "POST"])
def index():
    error = None
    try:
        items = library(force=request.method == "POST" and request.form.get("action") == "refresh")
    except (requests.RequestException, ValueError, KeyError) as exc:
        items = cache["items"]
        error = "Unable to refresh the Jellyfin library. Check your connection and settings. " + (str(exc) if isinstance(exc, ValueError) else "")
    by_id = {i["Id"]: i for i in items}
    slots = session.get("slots", [None] * 3)
    locked = session.get("locked", [False] * 3)
    mode = session.get("mode", "chaos")
    episodes_included = session.get("episodes_included", False)
    if mode == "both":
        mode = "chaos"
        session.update(slots=[None] * 3, locked=[False] * 3, used=[], mode=mode)
        slots, locked = [None] * 3, [False] * 3
    if request.method == "POST":
        action = request.form.get("action", "")
        new_mode = request.form.get("mode", mode)
        new_episodes = request.form.get("episodes_included") == "on" if "mode" in request.form else episodes_included
        if new_mode in ("movies", "shows", "chaos") and (new_mode != mode or (new_mode == "shows" and new_episodes != episodes_included)):
            mode, slots, locked = new_mode, [None] * 3, [False] * 3
            session["used"] = []
        episodes_included = new_episodes
        if action == "clear":
            locked = [False] * 3
        elif action.startswith("toggle") and action[6:] in ("0", "1", "2"):
            n = int(action[6:])
            if slots[n] in by_id:
                locked[n] = not locked[n]
        elif action == "spin":
            types = {"movies": {"Movie"}, "shows": {"Episode"} if episodes_included else {"Series"}, "chaos": {"Movie", "Episode"}}
            pool = [i["Id"] for i in items if i.get("Type") in types[mode]]
            used = set(session.get("used", []))
            for n in range(3):
                if locked[n] and slots[n] in pool:
                    continue
                occupied = {slots[j] for j in range(3) if j != n and (locked[j] or j < n)}
                choices = [x for x in pool if x not in used and x not in occupied]
                if not choices:
                    used.clear()
                    choices = [x for x in pool if x not in occupied]
                slots[n] = random.choice(choices) if choices else None
                if slots[n]:
                    used.add(slots[n])
            session["used"] = list(used)[-500:]
        session.update(slots=slots, locked=locked, mode=mode, episodes_included=episodes_included)
        if not error:
            return redirect(url_for("index"))
    return render_template("index.html", slots=[by_id.get(x) for x in slots], locked=locked, mode=mode, episodes_included=episodes_included, error=error, count=len(items))


@app.get("/artwork/<item_id>")
def artwork(item_id):
    item = next((i for i in cache["items"] if i["Id"] == item_id), None)
    if not item:
        abort(404)
    try:
        result = jellyfin(f"/Items/{item_id}/Images/Primary", {"maxWidth": 300})
        return Response(result.content, content_type=result.headers.get("Content-Type", "image/jpeg"), headers={"Cache-Control": "private, max-age=3600"})
    except requests.RequestException:
        series_id = item.get("SeriesId") if item.get("Type") == "Episode" else None
        if series_id and any(i["Id"] == series_id and i.get("Type") == "Series" for i in cache["items"]):
            try:
                result = jellyfin(f"/Items/{series_id}/Images/Primary", {"maxWidth": 300})
                return Response(result.content, content_type=result.headers.get("Content-Type", "image/jpeg"), headers={"Cache-Control": "private, max-age=3600"})
            except requests.RequestException:
                pass
        abort(404)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
