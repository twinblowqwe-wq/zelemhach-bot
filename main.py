
import os
import re
import time
import random
import logging
import sqlite3

from contextlib import contextmanager
from datetime import datetime, timezone

from telegram import Update
from telegram.error import Forbidden, TelegramError
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ChatMemberHandler,
    ContextTypes,
    filters,
)

# ==========================================
# НАСТРОЙКИ
# ==========================================

TOKEN = os.getenv(8998002727:AAFQAs7e_NOk4KTJdURz3nJQ0k0cgbxhfp0)
DB_PATH = os.getenv("DB_PATH", "zelemhach.db")

MIN_POST_INTERVAL = 3600       # 60 минут
MAX_POST_INTERVAL = 7200       # 120 минут
MAX_MESSAGES = 5000
MAX_ARCHIVE_MESSAGES = 100
REPLY_COOLDOWN = 3

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)

logger = logging.getLogger("zelemhach")


# ==========================================
# ЛИЧНОСТЬ ЗЕЛЕМХАЧА
# ==========================================

MELLSTROY_QUOTES = [
    "Шо ты лысый, плаки-плаки или нормалдаки?",
    "Пошла возня.",
    "Что за бизнес?",
    "Привет, Артур.",
    "Я мама птица.",
]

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
    "кто разрешил вам пользоваться интернетом?",
    "я сейчас всё объясню, но сам не понимаю что",
    "аренда мозга закончилась, возвращаюсь в чат",
    "мне поступил сигнал из Мытищ",
    "это не чат, это социальный эксперимент",
    "кто-нибудь объяснит, что здесь происходит?",
    "я не вмешиваюсь, я фиксирую деградацию",
    "поцы, у меня плохие новости. я всё понял",
    "здесь должен был быть умный комментарий, но он не загрузился",
    "я вижу перспективы. правда, не вижу какие",
]

STOP_WORDS = {
    "зелемхач", "зелимхач", "который", "которая", "которые",
    "почему", "потому", "вообще", "просто", "сейчас",
    "такой", "такая", "такое", "этого", "этот", "эта",
    "меня", "тебя", "себя", "него", "чтобы", "когда",
    "тогда", "зачем", "может", "будет", "быть", "если",
    "только", "очень", "ещё", "уже", "здесь", "короче",
    "привет", "которого", "которая", "которому",
    "этим", "этими", "своего", "своими", "ничего",
    "кажется", "ладно", "давай", "можешь",
}


# ==========================================
# БАЗА ДАННЫХ
# ==========================================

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
            CREATE TABLE IF NOT EXISTS chats (
                chat_id INTEGER PRIMARY KEY,
                title TEXT NOT NULL DEFAULT '',
                chaos_enabled INTEGER NOT NULL DEFAULT 0,
                next_post_at REAL NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
        """)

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

        # Поддержка старой версии базы
        columns = {
            row[1]
            for row in con.execute(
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


def register_chat(chat):
    if chat.type not in ("group", "supergroup"):
        return

    now = time.time()

    with db_session() as con:
        con.execute(
            """
            INSERT OR IGNORE INTO chats
            (chat_id, title, chaos_enabled, next_post_at, created_at)
            VALUES (?, ?, 0, ?, ?)
            """,
            (
                chat.id,
                chat.title or "Группа без названия",
                now + random.randint(1800, 5400),
                datetime.now(timezone.utc).isoformat(),
            ),
        )

        con.execute(
            "UPDATE chats SET title = ? WHERE chat_id = ?",
            (chat.title or "Группа без названия", chat.id),
        )


def get_display_name(user):
    return (
        user.full_name or user.username or "поц"
    ).replace("\n", " ")[:80]


# ==========================================
# РАБОТА СО СЛОВАМИ И ПАМЯТЬЮ
# ==========================================

def extract_words(text):
    words = re.findall(
        r"[а-яёa-z0-9]{4,}",
        text.casefold(),
    )

    return [
        word for word in words
        if word not in STOP_WORDS and not word.isdigit()
    ]


def get_archive_words(chat_id):
    with db_session() as con:
        rows = con.execute(
            """
            SELECT message
            FROM messages
            WHERE chat_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (chat_id, MAX_ARCHIVE_MESSAGES),
        ).fetchall()

    words = []

    for row in rows:
        words.extend(extract_words(row[0]))

    return words


def save_message(chat_id, user, message):
    with db_session() as con:
        consent = con.execute(
            """
            SELECT 1
            FROM consents
            WHERE chat_id = ? AND user_id = ?
            """,
            (chat_id, user.id),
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
                chat_id,
                user.id,
                get_display_name(user),
                message[:500],
                datetime.now(timezone.utc).isoformat(),
            ),
        )

        con.execute(
            """
            DELETE FROM messages
            WHERE chat_id = ?
            AND id NOT IN (
                SELECT id
                FROM messages
                WHERE chat_id = ?
                ORDER BY id DESC
                LIMIT ?
            )
            """,
            (chat_id, chat_id, MAX_MESSAGES),
        )


# ==========================================
# ГЕНЕРАТОР ОТВЕТОВ
# ==========================================

def build_reply(chat_id, incoming_text):
    current_words = extract_words(incoming_text)
    archive_words = get_archive_words(chat_id)

    if not current_words:
        current_words = ["масса", "поцы", "бизнес"]

    if not archive_words:
        archive_words = ["мелстройность", "возня", "бурмалда"]

    first = random.choice(current_words)
    second = random.choice(archive_words)
    third = random.choice(archive_words)

    original_replies = [
        f"БРАТ, ТЫ МНЕ ПРО {first}, А Я ТЕБЕ ПРО {second}. "
        "КАКОЙ БИЗНЕС МЫ СЕЙЧАС СТРОИМ?",

        f"Я МАМА ПТИЦА, НО ДАЖЕ МНЕ НЕ ПОД СИЛУ "
        f"ПЕРЕВАРИТЬ ТВОЙ {first}.",

        f"ПОЦЫ, Я ТУТ ОБНАРУЖИЛ {first} И {second}. "
        "МЫТИЩИ УЖЕ НЕ БУДУТ ПРЕЖНИМИ.",

        f"ТЫ СЕЙЧАС СКАЗАЛ {first}, А Я УЖЕ "
        f"ПЯТЫЙ ЧАС ДУМАЮ ПРО {second}.",

        f"МНЕ КАЖЕТСЯ, {first} И {second} "
        "ЭТО ДВЕ СТОРОНЫ ОДНОГО БУРМАЛДА.",

        f"Я НЕ ПОНЯЛ, НО ПОДДЕРЖИВАЮ. "
        f"{first.upper()}! {second.upper()}! ПОШЛА ВОЗНЯ!",

        f"ПОЦ, ТВОЙ {first} В СОЧЕТАНИИ С {second} "
        "ВЫЗВАЛО У МЕНЯ НЕОБРАТИМУЮ МЕЛСТРОЙНОСТЬ.",

        f"ВЫ ВСЕ ОБСУЖДАЕТЕ {first}, "
        f"А КТО-НИБУДЬ ПОДУМАЛ ПРО {third}?",

        f"СРОЧНО СОБИРАЕМ СОВЕТ ПО {first}. "
        f"АРТУР УЖЕ В КУРСЕ, {second} ПОД КОНТРОЛЕМ.",

        f"БЛЯ, Я ХОТЕЛ ОТВЕТИТЬ НОРМАЛЬНО, "
        f"НО УВИДЕЛ {first} И ПОШЛА ВОЗНЯ.",

        f"БРАТ, ТЫ СКАЗАЛ {first}, "
        f"А Я УЖЕ ПОДКЛЮЧИЛ К ЭТОМУ {second}. "
        "КОНЦА НЕ БУДЕТ.",

        f"Я СЛЫШАЛ ПРО {first}, НО {second} "
        "В ЭТОМ ЧАТЕ — ЭТО УЖЕ ПЕРЕБОР.",
    ]

    quote = random.choice(MELLSTROY_QUOTES)

    quote_replies = [
        f"«{quote}» БРАТ, А ТЕПЕРЬ ОБЪЯСНИ, "
        f"КАКОЕ ОТНОШЕНИЕ К ЭТОМУ ИМЕЕТ {first}.",

        f"{quote} Я МЕЖДУ ПРОЧИМ ЗАПИСАЛ "
        f"ТВОЙ {first} В ИСТОРИЮ ЧАТА.",

        f"«{quote}» И ТУТ Я ВСПОМНИЛ ПРО {second}. "
        "НЕ СПРАШИВАЙТЕ.",

        f"{quote} ПОЦЫ, МНЕ КАЖЕТСЯ, "
        f"МЫ НАШЛИ НОВУЮ {first.upper()}ОСТЬ.",

        f"«{quote}» Я БЫ ЕЩЁ ДОБАВИЛ {first}, "
        "НО МЕНЯ УЖЕ СЛИШКОМ МНОГО ДЛЯ ЭТОГО ЧАТА.",
    ]

    # 35% мемных отсылок, 65% оригинальных ответов
    if random.random() < 0.35:
        return random.choice(quote_replies)

    return random.choice(original_replies)


# ==========================================
# КОМАНДЫ
# ==========================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat

    if chat and chat.type in ("group", "supergroup"):
        register_chat(chat)

    await update.effective_message.reply_text(
        "ЗЕЛЕМХАЧ ПРОСНУЛСЯ.\n\n"
        "Обращайся ко мне по имени, и я отвечу.\n\n"
        "/id — ID беседы\n"
        "/help — список команд\n"
        "/rememberme — включить память\n"
        "/forgetme — удалить свою историю\n"
        "/memory — статистика памяти\n"
        "/enablechaos — включить вбросы\n"
        "/disablechaos — выключить вбросы\n"
        "/status — состояние Зелемхача"
    )


async def help_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await update.effective_message.reply_text(
        "🧠 КОМАНДЫ ЗЕЛЕМХАЧА\n\n"
        "/id — ID группы\n"
        "/rememberme — согласиться на сохранение сообщений\n"
        "/forgetme — удалить свою историю и отключить память\n"
        "/memory — статистика архива\n"
        "/status — состояние бота\n"
        "/enablechaos — включить самостоятельные вбросы (админ)\n"
        "/disablechaos — выключить самостоятельные вбросы (админ)\n\n"
        "Чтобы получить ответ, напиши «зелемхач» или «зелимхач» "
        "в любом сообщении."
    )


async def id_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    chat = update.effective_chat

    if chat:
        await update.effective_message.reply_text(
            f"ID этого чата: {chat.id}"
        )


async def is_admin(update, context):
    chat = update.effective_chat
    user = update.effective_user

    if not chat or not user:
        return False

    try:
        admins = await context.bot.get_chat_administrators(chat.id)

        return any(
            member.user.id == user.id
            for member in admins
        )

    except TelegramError:
        logger.exception("Не удалось проверить администратора")
        return False


async def enablechaos_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    chat = update.effective_chat
    msg = update.effective_message

    if chat.type not in ("group", "supergroup"):
        await msg.reply_text("Эту команду нужно писать в группе.")
        return

    register_chat(chat)

    if not await is_admin(update, context):
        await msg.reply_text(
            "Пошёл вон, поц. Включать хаос могут только администраторы."
        )
        return

    with db_session() as con:
        con.execute(
            """
            UPDATE chats
            SET chaos_enabled = 1, next_post_at = ?
            WHERE chat_id = ?
            """,
            (
                time.time() + random.randint(1800, 3600),
                chat.id,
            ),
        )

    await msg.reply_text(
        "😈 ХАОС ВКЛЮЧЁН.\n"
        "Зелемхач будет иногда самостоятельно вбрасывать сообщения."
    )


async def disablechaos_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    chat = update.effective_chat
    msg = update.effective_message

    if chat.type not in ("group", "supergroup"):
        await msg.reply_text("Эту команду нужно писать в группе.")
        return

    register_chat(chat)

    if not await is_admin(update, context):
        await msg.reply_text(
            "Только администратор может выключить хаос."
        )
        return

    with db_session() as con:
        con.execute(
            """
            UPDATE chats
            SET chaos_enabled = 0
            WHERE chat_id = ?
            """,
            (chat.id,),
        )

    await msg.reply_text(
        "Хаос выключен. Но я всё ещё здесь. Наблюдаю."
    )


async def status_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    chat = update.effective_chat

    if chat.type not in ("group", "supergroup"):
        await update.effective_message.reply_text(
            "Эта команда работает в группах."
        )
        return

    register_chat(chat)

    with db_session() as con:
        row = con.execute(
            """
            SELECT chaos_enabled
            FROM chats
            WHERE chat_id = ?
            """,
            (chat.id,),
        ).fetchone()

        count = con.execute(
            "SELECT COUNT(*) FROM messages WHERE chat_id = ?",
            (chat.id,),
        ).fetchone()[0]

        people = con.execute(
            "SELECT COUNT(*) FROM consents WHERE chat_id = ?",
            (chat.id,),
        ).fetchone()[0]

    enabled = bool(row and row[0])

    await update.effective_message.reply_text(
        "🧠 ЗЕЛЕМХАЧ: СТАТУС\n\n"
        f"Автовбросы: {'ВКЛЮЧЕНЫ' if enabled else 'ВЫКЛЮЧЕНЫ'}\n"
        f"Сообщений в памяти: {count}\n"
        f"Участников с памятью: {people}"
    )


async def rememberme_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    user = update.effective_user
    chat = update.effective_chat

    if chat.type not in ("group", "supergroup"):
        await update.effective_message.reply_text(
            "Включить память можно внутри группы."
        )
        return

    register_chat(chat)

    with db_session() as con:
        con.execute(
            """
            INSERT OR REPLACE INTO consents
            (chat_id, user_id, display_name, consented_at)
            VALUES (?, ?, ?, ?)
            """,
            (
                chat.id,
                user.id,
                get_display_name(user),
                datetime.now(timezone.utc).isoformat(),
            ),
        )

    await update.effective_message.reply_text(
        f"{get_display_name(user)}, память включена. "
        "Теперь я могу сохранять твои новые текстовые сообщения."
    )


async def forgetme_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    user = update.effective_user
    chat = update.effective_chat

    if chat.type not in ("group", "supergroup"):
        await update.effective_message.reply_text(
            "Эта команда работает в группах."
        )
        return

    with db_session() as con:
        con.execute(
            """
            DELETE FROM messages
            WHERE chat_id = ? AND user_id = ?
            """,
            (chat.id, user.id),
        )

        con.execute(
            """
            DELETE FROM consents
            WHERE chat_id = ? AND user_id = ?
            """,
            (chat.id, user.id),
        )

    await update.effective_message.reply_text(
        "Всё, твоя история удалена. Память для тебя выключена."
    )


async def memory_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    chat = update.effective_chat

    if chat.type not in ("group", "supergroup"):
        await update.effective_message.reply_text(
            "Эта команда работает в группах."
        )
        return

    register_chat(chat)

    with db_session() as con:
        count = con.execute(
            """
            SELECT COUNT(*)
            FROM messages
            WHERE chat_id = ?
            """,
            (chat.id,),
        ).fetchone()[0]

        people = con.execute(
            """
            SELECT COUNT(*)
            FROM consents
            WHERE chat_id = ?
            """,
            (chat.id,),
        ).fetchone()[0]

    await update.effective_message.reply_text(
        f"🧠 В памяти: {count} сообщений.\n"
        f"Участников с включённой памятью: {people}."
    )


# ==========================================
# АВТОМАТИЧЕСКАЯ РЕГИСТРАЦИЯ ГРУПП
# ==========================================

async def bot_membership_changed(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    event = update.my_chat_member

    if not event:
        return

    chat = event.chat
    new_status = event.new_chat_member.status

    if chat.type not in ("group", "supergroup"):
        return

    if new_status in ("left", "kicked"):
        with db_session() as con:
            con.execute(
                """
                UPDATE chats
                SET chaos_enabled = 0
                WHERE chat_id = ?
                """,
                (chat.id,),
            )

        logger.info("Бот удалён из группы %s", chat.id)
        return

    register_chat(chat)

    logger.info(
        "Зарегистрирована группа: %s (%s)",
        chat.title,
        chat.id,
    )


# ==========================================
# ОБРАБОТКА СООБЩЕНИЙ
# ==========================================

async def handle_group_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    msg = update.effective_message
    user = update.effective_user
    chat = update.effective_chat

    if not msg or not msg.text or not user or user.is_bot:
        return

    if chat.type not in ("group", "supergroup"):
        return

    register_chat(chat)

    # Сохраняем только при согласии участника.
    if not msg.text.startswith("/"):
        save_message(chat.id, user, msg.text)

    # Проверяем обращение по имени.
    name_pattern = r"(?<!\w)(?:зелемхач|зелимхач)(?!\w)"

    if not re.search(
        name_pattern,
        msg.text,
        flags=re.IGNORECASE,
    ):
        return

    # Защита от спама: отдельно для каждого пользователя.
    cooldowns = context.chat_data.setdefault(
        "reply_cooldowns",
        {},
    )

    now = time.monotonic()
    last_reply = cooldowns.get(user.id, 0)

    if now - last_reply < REPLY_COOLDOWN:
        return

    cooldowns[user.id] = now

    if len(cooldowns) > 200:
        cooldowns.clear()

    reply = build_reply(chat.id, msg.text)

    await msg.reply_text(reply)


# ==========================================
# АВТОНОМНЫЕ ВБРОСЫ
# ==========================================

def make_random_post(chat_id):
    text = random.choice(RANDOM_MESSAGES)

    if random.random() < 0.20:
        text = random.choice(MELLSTROY_QUOTES)

    # Иногда достаём старую цитату конкретной группы.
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

    return text


async def autopost_tick(
    context: ContextTypes.DEFAULT_TYPE,
):
    now = time.time()

    # Не больше 10 групп за один проход.
    with db_session() as con:
        due_chats = con.execute(
            """
            SELECT chat_id
            FROM chats
            WHERE chaos_enabled = 1
            AND next_post_at <= ?
            ORDER BY next_post_at
            LIMIT 10
            """,
            (now,),
        ).fetchall()

    for (chat_id,) in due_chats:

        # Назначаем следующий вброс заранее.
        next_time = (
            time.time()
            + random.randint(
                MIN_POST_INTERVAL,
                MAX_POST_INTERVAL,
            )
        )

        with db_session() as con:
            con.execute(
                """
                UPDATE chats
                SET next_post_at = ?
                WHERE chat_id = ?
                """,
                (next_time, chat_id),
            )

        try:
            await context.bot.send_message(
                chat_id=chat_id,
                text=make_random_post(chat_id),
            )

            logger.info(
                "Вброс отправлен в группу %s",
                chat_id,
            )

        except Forbidden:
            logger.warning(
                "У бота нет доступа к группе %s. Автовбросы отключены.",
                chat_id,
            )

            with db_session() as con:
                con.execute(
                    """
                    UPDATE chats
                    SET chaos_enabled = 0
                    WHERE chat_id = ?
                    """,
                    (chat_id,),
                )

        except TelegramError:
            logger.exception(
                "Ошибка отправки сообщения в группу %s",
                chat_id,
            )


# ==========================================
# ОБРАБОТЧИК ОШИБОК
# ==========================================

async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE,
):
    logger.error(
        "Ошибка обработки обновления: %s",
        context.error,
    )


# ==========================================
# ЗАПУСК
# ==========================================

def main():
    if not TOKEN:
        raise RuntimeError(
            "Не задан BOT_TOKEN в переменных окружения!"
        )

    init_db()

    app = Application.builder().token(TOKEN).build()

    # Команды
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("id", id_command))
    app.add_handler(CommandHandler("rememberme", rememberme_command))
    app.add_handler(CommandHandler("forgetme", forgetme_command))
    app.add_handler(CommandHandler("memory", memory_command))
    app.add_handler(CommandHandler("status", status_command))
    app.add_handler(CommandHandler("enablechaos", enablechaos_command))
    app.add_handler(CommandHandler("disablechaos", disablechaos_command))

    # Автоматическая регистрация новых групп.
    app.add_handler(
        ChatMemberHandler(
            bot_membership_changed,
            ChatMemberHandler.MY_CHAT_MEMBER,
        )
    )

    # Все текстовые сообщения групп.
    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_group_message,
        )
    )

    app.add_error_handler(error_handler)

    # Проверяем все зарегистрированные группы раз в минуту.
    app.job_queue.run_repeating(
        autopost_tick,
        interval=60,
        first=30,
        name="zelemhach_multichat_autopost",
    )

    logger.info(
        "ЗЕЛЕМХАЧ ЗАПУЩЕН. МУЛЬТИЧАТНЫЙ РЕЖИМ АКТИВЕН."
    )

    app.run_polling(
        allowed_updates=Update.ALL_TYPES
    )


if __name__ == "__main__":
    main()
