"""
╔══════════════════════════════════════════════════════╗
║          TELEGRAM MOVIE BOT - Pyrogram               ║
║  Features: Movies, Broadcast, Force Join, Stats      ║
╚══════════════════════════════════════════════════════╝

SETUP INSTRUCTIONS:
───────────────────
1. Install dependencies:
      pip install pyrogram tgcrypto

2. Get API_ID & API_HASH from:
      https://my.telegram.org → "API Development Tools"

3. Get BOT_TOKEN from:
      @BotFather on Telegram → /newbot

4. Set your ADMIN_ID below (your Telegram numeric user ID)
      To find your ID: message @userinfobot on Telegram

5. (Optional) For Force Join, set FORCE_JOIN_CHANNELS list

6. Run the bot:
      python movie_bot.py
"""

# ─────────────────────────────────────────────
#  ✅ CONFIGURATION — FILL THESE IN BEFORE RUN
# ─────────────────────────────────────────────

API_ID = 0                    # 👈 Your API ID (integer)
API_HASH = "your_api_hash"   # 👈 Your API Hash (string)
BOT_TOKEN = "your_bot_token" # 👈 Your Bot Token from BotFather
ADMIN_ID = 123456789         # 👈 Your Telegram User ID (integer)

# Force Join Channels (set to [] to disable)
# Example: ["mychannel1", "mychannel2"]
FORCE_JOIN_CHANNELS = []      # 👈 Add channel usernames (without @) or leave []

# ─────────────────────────────────────────────
#  IMPORTS
# ─────────────────────────────────────────────

import sqlite3
import asyncio
import logging
from pyrogram import Client, filters
from pyrogram.types import (
    Message, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
)
from pyrogram.errors import (
    FloodWait, UserIsBlocked, InputUserDeactivated, PeerIdInvalid
)

# ─────────────────────────────────────────────
#  LOGGING SETUP
# ─────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)
logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────
#  DATABASE SETUP (SQLite)
# ─────────────────────────────────────────────

def init_db():
    """Initialize SQLite database with required tables."""
    conn = sqlite3.connect("movie_bot.db")
    cursor = conn.cursor()

    # Users table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Movies table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS movies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            file_id TEXT NOT NULL,
            caption TEXT,
            rating TEXT,
            year TEXT,
            added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.commit()
    conn.close()
    logger.info("✅ Database initialized.")


def add_user(user_id: int, username: str, first_name: str):
    """Add or update user in database."""
    conn = sqlite3.connect("movie_bot.db")
    cursor = conn.cursor()
    cursor.execute("""
        INSERT OR IGNORE INTO users (user_id, username, first_name)
        VALUES (?, ?, ?)
    """, (user_id, username, first_name))
    conn.commit()
    conn.close()


def get_all_users() -> list:
    """Return list of all user IDs."""
    conn = sqlite3.connect("movie_bot.db")
    cursor = conn.cursor()
    cursor.execute("SELECT user_id FROM users")
    rows = cursor.fetchall()
    conn.close()
    return [row[0] for row in rows]


def get_user_count() -> int:
    """Return total number of users."""
    conn = sqlite3.connect("movie_bot.db")
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM users")
    count = cursor.fetchone()[0]
    conn.close()
    return count


def get_movie_count() -> int:
    """Return total number of stored movies."""
    conn = sqlite3.connect("movie_bot.db")
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM movies")
    count = cursor.fetchone()[0]
    conn.close()
    return count


def save_movie(name: str, file_id: str, caption: str, rating: str, year: str):
    """Save a movie to the database."""
    conn = sqlite3.connect("movie_bot.db")
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO movies (name, file_id, caption, rating, year)
        VALUES (?, ?, ?, ?, ?)
    """, (name.lower(), file_id, caption, rating, year))
    conn.commit()
    conn.close()


def search_movie(query: str) -> list:
    """Search movies by name (case-insensitive partial match)."""
    conn = sqlite3.connect("movie_bot.db")
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, name, file_id, caption, rating, year
        FROM movies
        WHERE name LIKE ?
    """, (f"%{query.lower()}%",))
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_movie_by_id(movie_id: int):
    """Get a single movie by its ID."""
    conn = sqlite3.connect("movie_bot.db")
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, name, file_id, caption, rating, year
        FROM movies WHERE id = ?
    """, (movie_id,))
    row = cursor.fetchone()
    conn.close()
    return row


# ─────────────────────────────────────────────
#  FORCE JOIN HELPER
# ─────────────────────────────────────────────

async def check_force_join(client: Client, user_id: int) -> bool:
    """Check if user has joined all required channels. Returns True if OK."""
    if not FORCE_JOIN_CHANNELS:
        return True  # Feature disabled

    not_joined = []
    for channel in FORCE_JOIN_CHANNELS:
        try:
            member = await client.get_chat_member(channel, user_id)
            if member.status.name in ("BANNED", "LEFT", "RESTRICTED"):
                not_joined.append(channel)
        except Exception:
            not_joined.append(channel)

    return len(not_joined) == 0


def force_join_buttons() -> InlineKeyboardMarkup:
    """Return inline keyboard with join buttons for all channels."""
    buttons = []
    for channel in FORCE_JOIN_CHANNELS:
        buttons.append([
            InlineKeyboardButton(
                f"📢 Join @{channel}",
                url=f"https://t.me/{channel}"
            )
        ])
    buttons.append([
        InlineKeyboardButton("✅ I've Joined — Try Again", callback_data="check_join")
    ])
    return InlineKeyboardMarkup(buttons)


# ─────────────────────────────────────────────
#  BOT INITIALIZATION
# ─────────────────────────────────────────────

app = Client(
    "movie_bot_session",
    api_id=API_ID,
    api_hash=API_HASH,
    bot_token=BOT_TOKEN
)

# ─────────────────────────────────────────────
#  COMMAND: /start
# ─────────────────────────────────────────────

@app.on_message(filters.command("start") & filters.private)
async def start_command(client: Client, message: Message):
    """Handle /start command — register user and send welcome message."""
    user = message.from_user
    add_user(user.id, user.username or "", user.first_name or "")

    # Force join check
    if not await check_force_join(client, user.id):
        await message.reply(
            "🔒 **You must join our channels to use this bot!**\n\n"
            "Join all channels below, then click the button.",
            reply_markup=force_join_buttons()
        )
        return

    await message.reply(
        f"👋 **Welcome, {user.first_name}!**\n\n"
        "🎬 Use this bot to get movies.\n"
        "🔍 Search a movie using:\n"
        "   `/movie Movie Name`\n\n"
        "Stay tuned for updates! 🍿",
        quote=True
    )


# ─────────────────────────────────────────────
#  CALLBACK: Force Join Check Button
# ─────────────────────────────────────────────

@app.on_callback_query(filters.regex("^check_join$"))
async def check_join_callback(client: Client, callback: CallbackQuery):
    """Re-check if user has joined required channels after clicking button."""
    user_id = callback.from_user.id

    if await check_force_join(client, user_id):
        await callback.message.edit(
            "✅ **Verified! You can now use the bot.**\n\n"
            "Send `/start` to begin."
        )
    else:
        await callback.answer(
            "❌ You haven't joined all channels yet!", show_alert=True
        )


# ─────────────────────────────────────────────
#  COMMAND: /broadcast (Admin only)
# ─────────────────────────────────────────────

@app.on_message(filters.command("broadcast") & filters.private & filters.user(ADMIN_ID))
async def broadcast_command(client: Client, message: Message):
    """
    Admin replies to a message and sends /broadcast
    → Forwards that message to all users.
    """
    if not message.reply_to_message:
        await message.reply(
            "⚠️ **How to use broadcast:**\n\n"
            "1. Write or forward a message\n"
            "2. **Reply to it** with `/broadcast`"
        )
        return

    broadcast_msg = message.reply_to_message
    users = get_all_users()

    status_msg = await message.reply(f"📤 Broadcasting to {len(users)} users...")

    success = 0
    failed = 0

    for user_id in users:
        try:
            await broadcast_msg.copy(user_id)
            success += 1
        except FloodWait as e:
            await asyncio.sleep(e.value)
            try:
                await broadcast_msg.copy(user_id)
                success += 1
            except Exception:
                failed += 1
        except (UserIsBlocked, InputUserDeactivated, PeerIdInvalid):
            failed += 1
        except Exception as e:
            logger.warning(f"Broadcast failed for {user_id}: {e}")
            failed += 1

    await status_msg.edit(
        f"✅ **Broadcast Complete!**\n\n"
        f"👥 Total Users: `{len(users)}`\n"
        f"✔️ Sent: `{success}`\n"
        f"❌ Failed: `{failed}`"
    )


# ─────────────────────────────────────────────
#  MOVIE UPLOAD: Admin sends video/file with caption
# ─────────────────────────────────────────────

@app.on_message(
    filters.private &
    filters.user(ADMIN_ID) &
    (filters.video | filters.document | filters.audio)
)
async def upload_movie(client: Client, message: Message):
    """
    Admin uploads a file with this caption format:
    🎬 Movie Name: XYZ
    ⭐ Rating: 7.5
    📅 Year: 2025
    """
    caption = message.caption or ""
    lines = caption.strip().splitlines()

    movie_name = ""
    rating = "N/A"
    year = "N/A"

    for line in lines:
        if "Movie Name:" in line:
            movie_name = line.split("Movie Name:", 1)[-1].strip()
        elif "Rating:" in line:
            rating = line.split("Rating:", 1)[-1].strip()
        elif "Year:" in line:
            year = line.split("Year:", 1)[-1].strip()

    if not movie_name:
        await message.reply(
            "⚠️ **Caption format is wrong!**\n\n"
            "Please use this format:\n"
            "```\n🎬 Movie Name: Your Movie\n⭐ Rating: 8.0\n📅 Year: 2024\n```"
        )
        return

    # Get file_id from whatever type of file was sent
    if message.video:
        file_id = message.video.file_id
    elif message.document:
        file_id = message.document.file_id
    elif message.audio:
        file_id = message.audio.file_id
    else:
        file_id = None

    save_movie(
        name=movie_name,
        file_id=file_id,
        caption=caption,
        rating=rating,
        year=year
    )

    await message.reply(
        f"✅ **Movie Saved Successfully!**\n\n"
        f"🎬 **Name:** {movie_name}\n"
        f"⭐ **Rating:** {rating}\n"
        f"📅 **Year:** {year}"
    )


# ─────────────────────────────────────────────
#  COMMAND: /movie (Search movies)
# ─────────────────────────────────────────────

@app.on_message(filters.command("movie") & filters.private)
async def search_movie_command(client: Client, message: Message):
    """Search for a movie by name and show results with Download button."""
    # Force join check
    if not await check_force_join(client, message.from_user.id):
        await message.reply(
            "🔒 **Join our channels first!**",
            reply_markup=force_join_buttons()
        )
        return

    if len(message.command) < 2:
        await message.reply(
            "🔍 **Usage:** `/movie Movie Name`\n\n"
            "Example: `/movie Avengers`"
        )
        return

    query = " ".join(message.command[1:])
    results = search_movie(query)

    if not results:
        await message.reply(
            f"❌ **No movies found for:** `{query}`\n\n"
            "Try a different name or wait for admin to upload it."
        )
        return

    for movie in results[:5]:  # Show max 5 results
        movie_id, name, file_id, caption, movie_rating, movie_year = movie

        text = (
            f"🎬 **{name.title()}**\n"
            f"⭐ **Rating:** {movie_rating}\n"
            f"📅 **Year:** {movie_year}\n\n"
            f"Click below to download 👇"
        )

        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "⬇️ Download", callback_data=f"dl_{movie_id}"
            )]
        ])

        await message.reply(text, reply_markup=keyboard)


# ─────────────────────────────────────────────
#  CALLBACK: Download Movie
# ─────────────────────────────────────────────

@app.on_callback_query(filters.regex(r"^dl_(\d+)$"))
async def download_movie_callback(client: Client, callback: CallbackQuery):
    """Send the movie file when user clicks Download."""
    movie_id = int(callback.data.split("_")[1])
    user_id = callback.from_user.id

    # Force join check
    if not await check_force_join(client, user_id):
        await callback.answer("Join our channels first!", show_alert=True)
        return

    movie = get_movie_by_id(movie_id)
    if not movie:
        await callback.answer("❌ Movie not found!", show_alert=True)
        return

    movie_id, name, file_id, caption, rating, year = movie

    await callback.answer("⏳ Sending your movie...")
    try:
        await client.send_document(
            chat_id=user_id,
            document=file_id,
            caption=(
                f"🎬 **{name.title()}**\n"
                f"⭐ Rating: {rating}  |  📅 Year: {year}\n\n"
                f"Enjoy watching! 🍿"
            )
        )
    except Exception as e:
        logger.error(f"Failed to send movie {movie_id} to {user_id}: {e}")
        await client.send_message(
            user_id, "❌ Failed to send file. Please try again later."
        )


# ─────────────────────────────────────────────
#  COMMAND: /stats (Admin only)
# ─────────────────────────────────────────────

@app.on_message(filters.command("stats") & filters.private & filters.user(ADMIN_ID))
async def stats_command(client: Client, message: Message):
    """Show bot statistics to admin."""
    total_users = get_user_count()
    total_movies = get_movie_count()

    bot_info = await client.get_me()

    await message.reply(
        f"📊 **Bot Statistics**\n\n"
        f"🤖 Bot: @{bot_info.username}\n"
        f"👥 Total Users: `{total_users}`\n"
        f"🎬 Total Movies: `{total_movies}`\n"
        f"📢 Force Join Channels: `{len(FORCE_JOIN_CHANNELS)}`"
    )


# ─────────────────────────────────────────────
#  COMMAND: /help
# ─────────────────────────────────────────────

@app.on_message(filters.command("help") & filters.private)
async def help_command(client: Client, message: Message):
    """Show help message."""
    user_id = message.from_user.id
    is_admin = (user_id == ADMIN_ID)

    text = (
        "📖 **Bot Commands**\n\n"
        "👤 **User Commands:**\n"
        "  /start — Start the bot\n"
        "  /movie [name] — Search for a movie\n"
        "  /help — Show this message\n"
    )

    if is_admin:
        text += (
            "\n🔑 **Admin Commands:**\n"
            "  /broadcast — Reply to msg to broadcast\n"
            "  /stats — View bot statistics\n"
            "  📤 Upload a video/file with caption to add movie\n\n"
            "**Movie Caption Format:**\n"
            "```\n🎬 Movie Name: XYZ\n⭐ Rating: 7.5\n📅 Year: 2025\n```"
        )

    await message.reply(text)


# ─────────────────────────────────────────────
#  MAIN ENTRY POINT
# ─────────────────────────────────────────────

if __name__ == "__main__":
    init_db()
    logger.info("🚀 Movie Bot is starting...")
    app.run()
