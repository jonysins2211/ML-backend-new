# Title Sync Bot

Watches your Telegram DB channel for new uploads, fetches TMDB metadata,
and syncs each title into Supabase's `titles` table — so your Lovable
site updates automatically with no manual work.

## Files
- `app.py` — bot entry point (starts the client, plugins auto-load)
- `plugins/supabase_title_sync.py` — the actual watch/parse/fetch/sync logic
- `requirements.txt`, `runtime.txt`, `Procfile` — deployment config

## Setup

### 1. Get a Telegram API ID + Hash
https://my.telegram.org → API Development Tools (same ones you use for your other bots).

### 2. Config vars to set on Heroku / Koyeb

| Variable | Where to get it |
|---|---|
| `API_ID` | my.telegram.org |
| `API_HASH` | my.telegram.org |
| `BOT_TOKEN` | @BotFather |
| `DB_CHANNEL_ID` | forward a message from the channel to @userinfobot, or check your other bots' config |
| `TMDB_API_KEY` | themoviedb.org → Settings → API (v3 key or v4 token, either works) |
| `SYNC_API_URL` | the `/api/public/sync-title` URL Lovable gave you |
| `SYNC_API_SECRET` | the secret Lovable generated for the `x-sync-secret` header |

Note: this bot no longer talks to Supabase directly. It POSTs to your
Lovable app's own `/api/public/sync-title` endpoint, which handles the
database write server-side. This avoids needing any raw Supabase keys
in the bot at all.

Optional, for the button links on the site:
| Variable | Purpose |
|---|---|
| `BOT_USERNAME` | your bot's @username, used for the TELEGRAM button deep link |
| `PLAYER_BASE_URL` | base URL for the PLAYER button |
| `DOWNLOAD_BASE_URL` | base URL for the DOWNLOAD button |

If you skip the optional ones, those rows just won't get those links —
the site already hides buttons when the link is empty.

### 3. Deploy — Heroku
```
heroku create your-title-sync-bot
heroku config:set API_ID=... API_HASH=... BOT_TOKEN=... DB_CHANNEL_ID=... TMDB_API_KEY=... SUPABASE_URL=... SUPABASE_SERVICE_KEY=...
git init
git add .
git commit -m "init"
git push heroku main
heroku ps:scale worker=1
```

### 3. Deploy — Koyeb
Push this to a GitHub repo, connect it in Koyeb, set the same env vars,
and make sure the service type is a **Worker**, not a Web Service
(this bot has no HTTP server, it just runs the Telegram client).

### 4. Add the bot to your DB channel
Add `@your_bot_username` as an admin (or at least a member, if it's a
private channel it needs to be a member) of the channel you upload
files to, so it can see the messages.

### Testing
Upload a file to the DB channel with a filename like
`Kalki 2898 AD (2024) 1080p WEB-DL.mkv` and check the Heroku/Koyeb logs.
You should see `Synced title movie-XXXXX -> Supabase`, and the row
should appear in Supabase's Table Editor within a few seconds.
