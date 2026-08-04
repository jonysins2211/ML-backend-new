"""
supabase_title_sync.py

Drop this into your bot's plugins/ folder (matches your existing
plugins={"root": "plugins"} auto-load pattern).

Watches your DB channel for new uploads, parses the filename for
title + year, fetches metadata from TMDB, and upserts a row into
Supabase's `titles` table so your Lovable site picks it up automatically.

ENV VARS REQUIRED (set these in Heroku/Koyeb config vars):
    DB_CHANNEL_ID   -> the channel id your files land in (e.g. -100xxxxxxxxxx)
    TMDB_API_KEY    -> v3 api_key OR v4 bearer token (auto-detected)
    SYNC_API_URL    -> the Lovable sync endpoint, e.g.
                       https://project--xxxx.lovable.app/api/public/sync-title
    SYNC_API_SECRET -> the secret Lovable generated for the x-sync-secret header

    Optional, for the button links written into the row:
    BOT_USERNAME          -> your bot's @username (no @), used for TELEGRAM button deep link
    PLAYER_BASE_URL        -> e.g. https://yourfilestorebot.example.com/watch
    DOWNLOAD_BASE_URL      -> e.g. https://yourfilestorebot.example.com/dl

pip install httpx (if not already installed)
"""

import os
import re
import logging
from datetime import datetime

import httpx
from pyrogram import Client, filters
from pyrogram.types import Message

logger = logging.getLogger(__name__)

DB_CHANNEL_ID = int(os.environ["DB_CHANNEL_ID"])
TMDB_API_KEY = os.environ["TMDB_API_KEY"]
SYNC_API_URL = os.environ["SYNC_API_URL"]  # e.g. https://project--xxxx.lovable.app/api/public/sync-title
SYNC_API_SECRET = os.environ["SYNC_API_SECRET"]

BOT_USERNAME = os.environ.get("BOT_USERNAME", "")
PLAYER_BASE_URL = os.environ.get("PLAYER_BASE_URL", "")
DOWNLOAD_BASE_URL = os.environ.get("DOWNLOAD_BASE_URL", "")

TMDB_BASE = "https://api.themoviedb.org/3"
TMDB_IMG = "https://image.tmdb.org/t/p"

SYNC_HEADERS = {
    "x-sync-secret": SYNC_API_SECRET,
    "Content-Type": "application/json",
}

AUDIO_MAP = {
    "en": "English", "hi": "Hindi", "ta": "Tamil", "te": "Telugu",
    "ml": "Malayalam", "ko": "Korean", "ja": "Japanese",
    "es": "Spanish", "fr": "French",
}

# Matches things like: "Kalki 2898 AD (2024) 1080p WEB-DL.mkv"
# or "Pushpa 2 The Rule 2024 720p.mp4" — pulls a plausible title + year.
FILENAME_RE = re.compile(
    r"^(?P<title>.+?)[\.\s\(\[]*(?P<year>19\d{2}|20\d{2})[\.\s\)\]]*",
)

QUALITY_RE = re.compile(r"\b(HDCAM|CAMRip|WEB-?DL|HDRip|BluRay|Blu-ray|WEBRip|HDTC)\b", re.I)


def parse_filename(name: str) -> tuple[str, int | None, str | None]:
    """Best-effort extraction of title, year, quality tag from a filename/caption."""
    cleaned = name.replace("_", " ").replace(".", " ")
    quality_match = QUALITY_RE.search(cleaned)
    quality = quality_match.group(1).upper() if quality_match else None

    match = FILENAME_RE.search(cleaned)
    if match:
        title = re.sub(r"\s+", " ", match.group("title")).strip(" -_")
        year = int(match.group("year"))
        return title, year, quality

    # fallback: no year found, just clean the whole string
    title = re.sub(r"\s+", " ", cleaned).strip(" -_")
    return title, None, quality


def tmdb_auth_params_and_headers() -> tuple[dict, dict]:
    is_v4 = TMDB_API_KEY.count(".") == 2
    if is_v4:
        return {}, {"Authorization": f"Bearer {TMDB_API_KEY}", "accept": "application/json"}
    return {"api_key": TMDB_API_KEY}, {"accept": "application/json"}


async def tmdb_search(client: httpx.AsyncClient, title: str, year: int | None) -> dict | None:
    params, headers = tmdb_auth_params_and_headers()

    for kind, endpoint, year_key in (
        ("MOVIE", "/search/movie", "year"),
        ("SERIES", "/search/tv", "first_air_date_year"),
    ):
        q = {**params, "query": title, "language": "en-US"}
        if year:
            q[year_key] = year
        resp = await client.get(f"{TMDB_BASE}{endpoint}", params=q, headers=headers)
        if resp.status_code != 200:
            continue
        results = resp.json().get("results") or []
        if results:
            return {"kind": kind, "data": results[0]}

    return None


async def tmdb_detail(client: httpx.AsyncClient, kind: str, tmdb_id: int) -> dict:
    params, headers = tmdb_auth_params_and_headers()
    prefix = "movie" if kind == "MOVIE" else "tv"
    resp = await client.get(
        f"{TMDB_BASE}/{prefix}/{tmdb_id}",
        params={**params, "language": "en-US"},
        headers=headers,
    )
    resp.raise_for_status()
    return resp.json()


def img(path: str | None, size: str) -> str:
    return f"{TMDB_IMG}/{size}{path}" if path else "/placeholder.svg"


def build_row(kind: str, detail: dict, quality_tag: str | None, tg_message_id: int) -> dict:
    is_movie = kind == "MOVIE"
    date = detail.get("release_date") if is_movie else detail.get("first_air_date")
    year = int(date[:4]) if date else None
    minutes = detail.get("runtime") if is_movie else (detail.get("episode_run_time") or [None])[0]
    runtime = f"{minutes} min" if minutes else ("Series" if kind == "SERIES" else "—")
    lang = detail.get("original_language", "en")

    row_id = f"{'movie' if is_movie else 'tv'}-{detail['id']}"

    row = {
        "id": row_id,
        "name": detail.get("title") or detail.get("name") or "Untitled",
        "year": year,
        "rating": round(float(detail.get("vote_average") or 0), 1),
        "runtime": runtime,
        "quality": quality_tag or "WEB-DL",
        "audio": AUDIO_MAP.get(lang, lang.upper()),
        "kind": kind,
        "genres": [g["name"] for g in (detail.get("genres") or [])][:3],
        "overview": detail.get("overview") or "",
        "poster": img(detail.get("poster_path"), "w500"),
        "backdrop": img(detail.get("backdrop_path") or detail.get("poster_path"), "w780"),
    }

    if BOT_USERNAME:
        row["telegram_link"] = f"https://t.me/{BOT_USERNAME}?start=file_{tg_message_id}"
    if PLAYER_BASE_URL:
        row["player_link"] = f"{PLAYER_BASE_URL}/{tg_message_id}"
    if DOWNLOAD_BASE_URL:
        row["download_links"] = {
            "720p": f"{DOWNLOAD_BASE_URL}/{tg_message_id}?q=720p",
            "1080p": f"{DOWNLOAD_BASE_URL}/{tg_message_id}?q=1080p",
        }

    return row


async def upsert_title(client: httpx.AsyncClient, row: dict) -> None:
    resp = await client.post(
        SYNC_API_URL,
        headers=SYNC_HEADERS,
        json=row,
    )
    if resp.status_code not in (200, 201):
        logger.error("Sync API upsert failed [%s]: %s", resp.status_code, resp.text)
        raise RuntimeError(f"Sync API upsert failed: {resp.text}")
    logger.info("Synced title %s -> site", row["id"])


@Client.on_message(filters.chat(DB_CHANNEL_ID) & (filters.document | filters.video))
async def on_new_file(client: Client, message: Message):
    media = message.document or message.video
    raw_name = (message.caption or getattr(media, "file_name", None) or "").strip()
    if not raw_name:
        logger.warning("Message %s has no filename/caption to parse, skipping.", message.id)
        return

    title_guess, year_guess, quality_tag = parse_filename(raw_name)

    async with httpx.AsyncClient(timeout=15) as http:
        try:
            found = await tmdb_search(http, title_guess, year_guess)
            if not found:
                logger.warning("No TMDB match for '%s' (msg %s)", title_guess, message.id)
                return

            detail = await tmdb_detail(http, found["kind"], found["data"]["id"])
            row = build_row(found["kind"], detail, quality_tag, message.id)
            await upsert_title(http, row)
        except Exception:
            logger.exception("Failed to sync message %s", message.id)
            return

    logger.info("[%s] %s (%s) synced at %s", row["kind"], row["name"], row.get("year"), datetime.utcnow().isoformat())
