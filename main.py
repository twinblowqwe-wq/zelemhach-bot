
import os
import re
import random
import logging
import sqlite3

from contextlib import contextmanager
from datetime import datetime, timezone

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

TOKEN = os.getenv("BOT_TOKEN")
GROUP_ID_RAW = os.getenv("GROUP_ID", "").strip()
DB_PATH = os.getenv("DB_PATH", "zelemhach.db")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("zelemhach")


# Фразы и мемы
MELLSTROY_QUOTES = [
    "Шо ты лысый, плаки-плаки или нормалдаки?",
    "Пошла возня.",
    "Что за бизнес?",
    "Привет, Артур.",
    "Я мама птица.",
]

# Собственные фразы Зелемхача
RANDOM_MESSAGES = [
    "поцы я всё это время наблюдал",
    "кто сегодня главный по хуйне?",
    "зелемхач на связи, продолжаем деградацию",
    "мне кажется этот чат нуждается в ремонте",
    "масса, объясни происходящее",
    "я запомнил это. не спрашивайте зачем",
    "в чате обнаружен интеллект, владелец не найден",
    "перекличка дегенератов",
    "я провёл анализ чата. результаты засекречены",
    "мама птица вышла на охоту",
    "поцы, у меня вопрос к реальности",
    "кто разрешил вам пользоваться интернетом",
    "я сейчас всё объясню, но сам не понимаю что",
]

STOP_WORDS = {
    "зелемхач", "зелимхач", "который", "которая", "которые",
    "почему", "потому", "вообще", "просто", "сейчас",
    "такой", "такая", "такое", "этого", "этот", "эта",
    "меня", "тебя", "себя", "него", "него", "чтобы",
    "когда", "тогда", "зачем", "может", "будет", "быть",
    "если", "только", "очень", "ещё", "уже", "здесь",
    "короче", "бля", "хуй", "нахуй", "привет",
}


@contextmanager
def db_session():
    con = sqlite3.connect(DB_PATH, timeout=20)
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def init_db():
    directory = os.path.dirname(DB_PATH)

    if directory and DB_PATH != ":memory:":
        os.makedirs(directory, exist_ok=True)

    with db_session() as con:
        con.execute("PRAGMA journal_mode=WAL")

        con.execute("""
            CREATE TABLE IF NOT EXISTS consents (
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                display_name TEXT NOT NULL,
                consented_at TEXT NOT NULL,
                PRIMARY KEY (chat_id, user_id)
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                display_name TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        # Совместимость с предыдущими версиями
        columns = {
            row[1] for row in con.execute(
                "PRAGMA table_info(messages)"
            ).fetchall()
        }

        if "username" in columns and "display_name" not in columns:
            con.execute(
                "ALTER TABLE messages RENAME COLUMN username TO display_name"
            )

        con.execute("""
            CREATE INDEX IF NOT EXISTS idx_messages_chat
            ON messages(chat_id)
        """)

        con.execute("""
            CREATE INDEX IF NOT EXISTS idx_messages_user
            ON messages(chat_id, user_id)
        """)


def display_name(user):
    return (user.full_name or user.username or "поц").replace(
        "\n", " "
    )[:80]


def extract_words(text):
    words = re.findall(r"[а-яёa-z0-9]{4,}", text.casefold())

    return [
        word for word in words
        if word not in STOP_WORDS and not word.isdigit()
    ]


def get_archive_words(chat_id):
    """Получаем словарь из разрешённых для памяти сообщений."""
    with db_session() as con:
        rows = con.execute(
            """
            SELECT message FROM messages
            WHERE chat_id = ?
            ORDER BY id DESC LIMIT 100
            """,
            (chat_id,),
        ).fetchall()

    words = []

    for row in rows:
        words.extend(extract_words(row[0]))

    return words


def build_reply(chat_id, incoming_text):
    current_words = extract_words(incoming_text)
    archive_words = get_archive_words(chat_id)

    if not current_words:
        current_words = ["масса", "поцы", "бизнес"]

    if not archive_words:
        archive_words = ["мелстройность", "возня", "бурмалда"]

    # Берём слова непосредственно из обращения
    first = random.choice(current_words)

    # И слова из истории беседы
    second = random.choice(archive_words)
    third = random.choice(archive_words)

    # Иногда повторяем одно слово, чтобы получалась дичь
    if random.random() < 0.3:
        third = first

    # Оригинальные конструкции
    original_replies = [
        f"БРАТ, ТЫ МНЕ ПРО {first}, А Я ТЕБЕ ПРО {second}. "
        f"КАКОЙ БИЗНЕС МЫ СЕЙЧАС СТРОИМ?",

        f"Я МАМА ПТИЦА, НО ДАЖЕ МНЕ НЕ ПОД СИЛУ "
        f"ПЕРЕВАРИТЬ ТВОЙ {first}.",

        f"ПОЦЫ, Я ТУТ ОБНАРУЖИЛ {first} И {second}. "
        f"МЫТИЩИ УЖЕ НЕ БУДУТ ПРЕЖНИМИ.",

        f"ТЫ СЕЙЧАС СКАЗАЛ {first}, А Я УЖЕ "
        f"ПЯТЫЙ ЧАС ДУМАЮ ПРО {second}.",

        f"МНЕ КАЖЕТСЯ, {first} И {second} "
        f"ЭТО ДВЕ СТОРОНЫ ОДНОГО БУРМАЛДА.",

        f"Я НЕ ПОНЯЛ, НО ПОДДЕРЖИВАЮ. "
        f"{first.upper()}! {second.upper()}! ПОШЛА ВОЗНЯ!",

        f"ПОЦ, ТВОЙ {first} В СОЧЕТАНИИ С {second} "
        f"ВЫЗВАЛО У МЕНЯ НЕОБРАТИМУЮ МЕЛСТРОЙНОСТЬ.",

        f"ВЫ ВСЕ ОБСУЖДАЕТЕ {first}, "
        f"А КТО-НИБУДЬ ПОДУМАЛ ПРО {third}? "
        f"Я ВОТ ПОДУМАЛ И ПОЖАЛЕЛ.",

        f"СРОЧНО СОБИРАЕМ СОВЕТ ПО {first}. "
        f"АРТУР УЖЕ В КУРСЕ, {second} ПОД КОНТРОЛЕМ.",

        f"БЛЯ, Я ХОТЕЛ ОТВЕТИТЬ НОРМАЛЬНО, "
        f"НО УВИДЕЛ {first} И ПОШЛА ВОЗНЯ.",
    ]

    # Цитата + собственный ответ
    quote_replies = [
        lambda q: f"«{q}» БРАТ, А ТЕПЕРЬ ОБЪЯСНИ МНЕ, "
                  f"КАКОЕ ОТНОШЕНИЕ К ЭТОМУ ИМЕЕТ {first}.",

        lambda q: f"{q} Я МЕЖДУ ПРОЧИМ ЗАПИСАЛ "
                  f"ТВОЙ {first} В ИСТОРИЮ ЧАТА.",

        lambda q: f"«{q}» И ТУТ Я ВСПОМНИЛ ПРО {second}. "
                  f"НЕ СПРАШИВАЙТЕ.",

        lambda q: f"{q} ПОЦЫ, МНЕ КАЖЕТСЯ, "
                  f"МЫ НАШЛИ НОВЫЙ СЕЗОН: {first.upper()}ОСТЬ.",

        lambda q: f"«{q}» Я БЫ ЕЩЁ ДОБАВИЛ {first}, "
                  f"НО МЕНЯ УЖЕ СЛИШКОМ МНОГО ДЛЯ ЭТОГО ЧАТА.",
    ]

    # 35% — узнаваемые фразы, остальное — оригинальная дичь
    if random.random() < 0.35:
        quote = random.choice(MELLSTROY_QUOTES)
        return random.choice(quote_replies)(quote)

    return random.choice(original_replies)


# Команды

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        "ЗЕЛЕМХАЧ ПРОСНУЛСЯ.\n\n"
        "Обращайся ко мне по имени, и я отвечу.\n\n"
        "/id — ID чата\n"
        "/rememberme — включить память\n"
        "/forgetme — удалить свою историю\n"
        "/memory — статистика памяти"
    )


async def id_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        f"ID этого чата: {update.effective_chat.id}"
    )


async def rememberme_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    user = update.effective_user
    chat = update.effective_chat

    with db_session() as con:
        con.execute(
            """
            INSERT OR REPLACE INTO consents
            VALUES (?, ?, ?, ?)
            """,
            (
                chat.id,
                user.id,
                display_name(user),
                datetime.now(timezone.utc).isoformat(),
            ),
        )

    await update.effective_message.reply_text(
        f"{display_name(user)}, память включена. "
        "Теперь я могу запоминать твои сообщения."
    )


async def forgetme_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    user = update.effective_user
    chat = update.effective_chat

    with db_session() as con:
        con.execute(
            "DELETE FROM messages WHERE chat_id = ? AND user_id = ?",
            (chat.id, user.id),
        )

        con.execute(
            "DELETE FROM consents WHERE chat_id = ? AND user_id = ?",
            (chat.id, user.id),
        )

    await update.effective_message.reply_text(
        "Всё, твоя история удалена. Память выключена."
    )


async def memory_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    chat_id = update.effective_chat.id

    with db_session() as con:
        count = con.execute(
            "SELECT COUNT(*) FROM messages WHERE chat_id = ?",
            (chat_id,),
        ).fetchone()[0]

        people = con.execute(
            "SELECT COUNT(*) FROM consents WHERE chat_id = ?",
            (chat_id,),
        ).fetchone()[0]

    await update.effective_message.reply_text(
        f"🧠 В памяти: {count} сообщений.\n"
        f"Участников с включённой памятью: {people}."
    )


# Сохранение сообщений

async def remember_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    msg = update.effective_message
    user = update.effective_user
    chat = update.effective_chat

    if not msg or not msg.text or not user or user.is_bot:
        return

    if msg.text.startswith("/"):
        return

    with db_session() as con:
        consent = con.execute(
            """
            SELECT 1 FROM consents
            WHERE chat_id = ? AND user_id = ?
            """,
            (chat.id, user.id),
        ).fetchone()

        if not consent:
            return

        con.execute(
            """
            INSERT INTO messages
            (chat_id, user_id, display_name, message, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                chat.id,
                user.id,
                display_name(user),
                msg.text[:500],
                datetime.now(timezone.utc).isoformat(),
            ),
        )

        # Храним максимум 5000 сообщений на чат
        con.execute(
            """
            DELETE FROM messages
            WHERE chat_id = ?
            AND id NOT IN (
                SELECT id FROM messages
                WHERE chat_id = ?
                ORDER BY id DESC LIMIT 5000
            )
            """,
            (chat.id, chat.id),
        )


# Общение с Зелемхачем

async def respond_to_name(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    msg = update.effective_message
    user = update.effective_user
    chat = update.effective_chat

    if not msg or not msg.text or not user or user.is_bot:
        return

    text = msg.text.casefold()

    if "зелемхач" not in text and "зелимхач" not in text:
        return

    # Защита от спама
    now = datetime.now(timezone.utc).timestamp()
    last = context.chat_data.get("last_zel_reply", 0)

    if now - last < 3:
        return

    context.chat_data["last_zel_reply"] = now

    reply = build_reply(chat.id, msg.text)

    await msg.reply_text(reply)


# Самостоятельные вбросы

async def random_message(context: ContextTypes.DEFAULT_TYPE):
    chat_id = context.job.chat_id

    if random.random() < 0.2:
        text = random.choice(MELLSTROY_QUOTES)
    else:
        text = random.choice(RANDOM_MESSAGES)

    # Иногда достаём старую цитату из архива
    if random.random() < 0.25:
        with db_session() as con:
            row = con.execute(
                """
                SELECT display_name, message
                FROM messages
                WHERE chat_id = ?
                ORDER BY RANDOM()
                LIMIT 1
                """,
                (chat_id,),
            ).fetchone()

        if row:
            name, old_message = row
            text = (
                f"📜 АРХИВ ЗЕЛЕМХАЧА\n"
                f"{name}: «{old_message[:250]}»"
            )

    await context.bot.send_message(
        chat_id=chat_id,
        text=text,
    )


async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE,
):
    logger.error("Ошибка: %s", context.error)


def main():
    if not TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN")

    init_db()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("id", id_command))
    app.add_handler(CommandHandler("rememberme", rememberme_command))
    app.add_handler(CommandHandler("forgetme", forgetme_command))
    app.add_handler(CommandHandler("memory", memory_command))

    # Первый обработчик сохраняет сообщения
    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            remember_message,
        ),
        group=0,
    )

    # Второй обработчик отвечает на обращение по имени
    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            respond_to_name,
        ),
        group=1,
    )

    app.add_error_handler(error_handler)

    if GROUP_ID_RAW:
        group_id = int(GROUP_ID_RAW)

        app.job_queue.run_repeating(
            random_message,
            interval=3600,
            first=1800,
            chat_id=group_id,
            name="zelemhach_random_messages",
        )

        logger.info("Автоматические вбросы включены")
    else:
        logger.warning("GROUP_ID не задан")

    logger.info("ЗЕЛЕМХАЧ ЗАПУЩЕН")

    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
