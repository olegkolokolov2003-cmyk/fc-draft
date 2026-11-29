
import os
import asyncio
import threading
import logging

from flask import Flask
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
)

logging.basicConfig(level=logging.INFO)

TOKEN = os.getenv("BOT_TOKEN")

web_app = Flask(__name__)


@web_app.get("/")
def home():
    return "FC DRAFT server is running!"


async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    await update.message.reply_text(
        "⚽ Добро пожаловать в FC DRAFT!\n\n"
        "Скоро здесь начнётся твой путь к футбольной команде мечты.\n\n"
        "Готовься собирать состав, побеждать и зарабатывать монеты!"
    )


def run_bot():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    application = (
        Application.builder()
        .token(TOKEN)
        .build()
    )

    application.add_handler(
        CommandHandler("start", start)
    )

    application.run_polling()


if __name__ == "__main__":
    if not TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN")

    bot_thread = threading.Thread(
        target=run_bot,
        daemon=True
    )
    bot_thread.start()

    port = int(os.environ.get("PORT", 10000))

    web_app.run(
        host="0.0.0.0",
        port=port
    )
