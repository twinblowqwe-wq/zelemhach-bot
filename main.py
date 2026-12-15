
import os
import random
import sqlite3
import logging
from datetime import datetime

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

TOKEN = os.getenv("BOT_TOKEN")

logging.basicConfig(level=logging.INFO)

DB = "zelemhach.db"

RANDOM_MESSAGES = [
    "поцы я всё это время наблюдал",
    "кто сегодня главный по хуйнe",
    "зелемхач на связи, расходимся",
    "мне кажется этот чат нуждается в ремонте",
    "масса, объясни происходящее",
    "я запомнил это. не спрашивайте зачем",
    "в чате обнаружен интеллект. пока не установлен чей",
    "здравствуйте, уважаемые поцы",
    "это вообще законно быть настолько странными",
    "поцы, перекличка дегенератов",
]


def init_db():
    with sqlite3.connect(DB) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER,
                user_id INTEGER,
                username TEXT,
                message TEXT,
                created_at TEXT
            )
        """)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "ЗЕЛЕМХАЧ ПРОСНУЛСЯ.\n"
        "Я буду наблюдать за поцами и иногда вбрасывать дичь."
    )


async def remember(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    user = update.effective_user
    chat = update.effective_chat

    if not msg or not msg.text or not user or not chat:
        return

    if user.is_bot:
        return

    # Не сохраняем команды
    if msg.text.startswith("/"):
        return

    with sqlite3.connect(DB) as con:
        con.execute(
            """
            INSERT INTO messages
            (chat_id, user_id, username, message, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                chat.id,
                user.id,
                user.username or user.first_name,
                msg.text[:1000],
                datetime.now().isoformat(),
            ),
        )


async def random_message(context: ContextTypes.DEFAULT_TYPE):
    chat_id = context.job.chat_id

    # Иногда выдаём старую цитату
    if random.random() < 0.25:
        with sqlite3.connect(DB) as con:
            row = con.execute(
                """
                SELECT username, message
                FROM messages
                WHERE chat_id = ?
                ORDER BY RANDOM()
                LIMIT 1
                """,
                (chat_id,),
            ).fetchone()

        if row:
            username, message = row
            text = f"📜 ВОСКРЕСАЕТ АРХИВ:\n{username}: «{message}»"
        else:
            text = random.choice(RANDOM_MESSAGES)
    else:
        text = random.choice(RANDOM_MESSAGES)

    await context.bot.send_message(chat_id=chat_id, text=text)


async def memory_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    chat_id = update.effective_chat.id

    with sqlite3.connect(DB) as con:
        count = con.execute(
            "SELECT COUNT(*) FROM messages WHERE chat_id = ?",
            (chat_id,),
        ).fetchone()[0]

    await update.message.reply_text(
        f"🧠 Зелемхач запомнил {count} сообщений этого чата."
    )


def main():
    if not TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN!")

    init_db()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("memory", memory_command))
    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            remember,
        )
    )

    # Вбросы каждые 30–90 минут
    app.job_queue.run_repeating(
        random_message,
        interval=3600,
        first=1800,
        chat_id=int(os.getenv("GROUP_ID", "0")),
    )

    app.run_polling()


if __name__ == "__main__":
    main()
