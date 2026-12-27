# Just Pick v2

A Flask slot machine for choosing movies and shows from Jellyfin. Lock favorites and spin the remaining slots; details and artwork come from Jellyfin.

Version 2 uses Jellyfin in place of the manually maintained movie list and OMDb. The original text-file version is preserved at [v1.0.0](https://github.com/element665/Just_Pick/tree/v1.0.0). Existing v1 deployments must configure their Jellyfin connection when moving to v2.

## Docker

Run `docker compose up -d --build`, then open `http://localhost:3344` (or your server's address on port 3344). Open **Settings**, enter your Jellyfin server URL and API key, select **Load Users**, choose an account, then select **Test & Save**. Create a key in Jellyfin's Dashboard under API Keys. Use an address the container can reach: `localhost` inside the container refers to the container itself.

To use the published multi-architecture image instead of building locally, replace `build: .` in `compose.yaml` with `image: element665/justpick:jellyfin`, then run `docker compose up -d`. The existing `latest` tag remains on the original release.

Settings are stored in the `justpick-data` Docker volume and survive container recreation. The API key is stored in plaintext in that volume, with restrictive file permissions; protect access to the volume and backups. Settings are available to anyone who can reach Just Pick, so keep the app on a trusted network or protect it with an authenticated reverse proxy. Use HTTPS on untrusted networks. The key field is never displayed again; leave it blank to keep the current key.

## Local Python

Install with `python -m pip install -r requirements.txt` and run `python just_pick.py`. Open `http://localhost:5000` and configure Settings. Configuration is saved in `./data`; set `JUSTPICK_CONFIG_DIR` to change that location. Existing `JELLYFIN_URL`, `JELLYFIN_API_KEY`, and `JELLYFIN_USER_ID` environment variables are used until settings are saved. Saved settings then take precedence.

The library is cached for 30 minutes by default; set `LIBRARY_CACHE_SECONDS` to change this or use Refresh Library. Refresh errors retain the last successful cache. Restarting clears the cache. Set a stable `SECRET_KEY` environment variable to keep browser sessions valid across restarts; otherwise a temporary key is generated.

Each browser has its own slots and locks. Movies chooses films. Shows chooses whole series, or individual episodes when Episodes Included is checked. Chaos chooses uniformly among individual movies and episodes (including specials). A series with many episodes therefore has more chances to appear in episode selections. Other video types, such as home videos and music videos, are not included. The app displays choices; it does not start playback.
