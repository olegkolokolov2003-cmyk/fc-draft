
import os
import threading
import logging

from flask import Flask, render_template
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
    return render_template("index.html")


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
    application = (
        Application.builder()
        .token(TOKEN)
        .build()
    )

    application.add_handler(
        CommandHandler("start", start)
    )

    application.run_polling()


def run_web():
    port = int(os.environ.get("PORT", 10000))

    web_app.run(
        host="0.0.0.0",
        port=port
    )


if __name__ == "__main__":
    if not TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN")

    web_thread = threading.Thread(
        target=run_web,
        daemon=True
    )
    web_thread.start()

    run_bot()


