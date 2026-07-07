# Phoenix Local Media Ecosystem

This directory houses the bare-metal service orchestration and drive mapping mappings for the local media streaming ecosystem on the Mini PC (`pheonix`).

---

## 1. Storage Vault Layout

All media is saved directly to the dedicated physical 230G storage partition (`/dev/sdd1`) mounted at:
`/media/dale/AI_MODELS/vault/`

The ingestion pipelines automatically categorize and route downloads into the following static paths:
- 🎬 **Movies & Videos:** `/media/dale/AI_MODELS/vault/movies/`
- 📺 **TV Shows:** `/media/dale/AI_MODELS/vault/tv/`
- 🎵 **Music & Audio:** `/media/dale/AI_MODELS/vault/music/`
- 🎙️ **Podcasts:** `/media/dale/AI_MODELS/vault/podcasts/`

---

## 2. Ingestion & Harvesting CLI Tools

We have installed and wrapped `yt-dlp` and `mutagen` inside `/home/dale/bin/` to provide high-speed, authenticated media harvesting:

### A. Media Ingestion Script (`harvest_media.py`)
Automatically downloads video, music, or podcast feeds, normalizes audio to MP3, embeds thumbnails, and cleans metadata tags (removing trailing video tags like "Official Video").

**Usage Examples:**
```bash
# Ingest YouTube Music or a track as MP3
harvest_media.py "https://music.youtube.com/watch?v=..."

# Ingest a standard YouTube video as MP4
harvest_media.py "https://www.youtube.com/watch?v=..."

# Ingest a Tubi movie (routes to movies/)
harvest_media.py "https://tubitv.com/movies/..."

# Ingest a Podcast RSS feed (downloads latest 5 episodes)
harvest_media.py "https://feeds.simplecast.com/..." --limit 5
```

### B. Cookie Session Extraction

To bypass bot checks and download from Google Pro (YouTube/YouTube Music) or Tubi accounts, yt-dlp requires Netscape-formatted cookies stored at `~/.config/yt-dlp/cookies.txt`. We have two utilities for this:

#### Option 1: Automated Playwright Flow (`get_youtube_cookies.js`)
If you have a GUI environment or are using Claude Code, you can run the automated script to launch a persistent Chromium browser context and extract the Netscape cookies file:
```bash
get_youtube_cookies.js
```
- If running headfully, complete the sign-in directly in the opened Chromium browser window.
- If running headlessly (or through Claude Code), the script will output screenshots to `~/walpurgis/media_services/login.png` which Claude Code can inspect to assist with element clicking/filling. Once logged in, it auto-extracts cookies and shuts down.

#### Option 2: Manual F12 Paste (`update_cookies.py`)
If you prefer to grab the raw HTTP cookie header from your own browser:
1. Log into YouTube or Tubi in your browser.
2. Press **F12** -> Network Tab. Refresh the page.
3. Select any document request, find the **Headers** tab, and copy the value of the `Cookie:` header.
4. Run:
   ```bash
   update_cookies.py
   ```
5. Paste the cookie header when prompted and press `Ctrl+D`. The script automatically parses it into Netscape format.


---

## 3. Web Service Presentation Layer

Both servers run containerized via Docker Compose under host user IDs (`1000:1000`) to preserve file ownership and permissions in the physical vault:

- **Jellyfin (Movies & TV):** `http://100.82.250.82:8096`
- **Navidrome (Audio & Podcasts):** `http://100.82.250.82:4533`

### Command Reference:
```bash
# Restart media servers
cd /home/dale/walpurgis/media_services
docker compose restart

# View logs
docker compose logs -f
```
