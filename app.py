"""
Title Sync Bot — entry point.

Watches your Telegram DB channel, fetches TMDB metadata for new
uploads, and syncs them into your Supabase `titles` table so your
Lovable site updates automatically.

Deploy the same way as your other pyrofork bots:
    Heroku: git push heroku main (Procfile handles the rest)
    Koyeb: point it at this repo, it'll pick up the Procfile/runtime.txt
"""

import os
import logging

from pyrogram import Client, idle

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logging.getLogger("pyrogram").setLevel(logging.WARNING)
logger = logging.getLogger("title-sync-bot")

API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"]
BOT_TOKEN = os.environ["BOT_TOKEN"]

app = Client(
    "title-sync-bot",
    api_id=API_ID,
    api_hash=API_HASH,
    bot_token=BOT_TOKEN,
    plugins={"root": "plugins"},
)


async def main():
    await app.start()
    me = await app.get_me()
    logger.info("Bot started as @%s", me.username)
    await idle()
    await app.stop()
    logger.info("Bot stopped.")


if __name__ == "__main__":
    app.run(main())
