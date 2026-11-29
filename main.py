
import os
import json
import asyncio
import threading
import logging
from flask import Flask, render_template
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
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


@web_app.get("/draft")
def draft_page():
    return render_template("draft.html")


@web_app.get("/players")
def players_page():
    with open("players.json", "r", encoding="utf-8") as file:
        player_data = json.load(file)

    players = player_data["players"]

    return render_template("players.html", players=players)
    @web_app.get("/team")
def team_page():
    return render_template("team.html")
@web_app.get("/match")
def match_page():
    return render_template("match.html")

async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    keyboard = [
        [
            InlineKeyboardButton(
                text="⚽ ОТКРЫТЬ FC DRAFT",
                web_app=WebAppInfo(
                    url="https://fc-draft.onrender.com"
                )
            )
        ]
    ]

    reply_markup = InlineKeyboardMarkup(keyboard)

    await update.message.reply_text(
        "⚽ Добро пожаловать в FC DRAFT!\n\n"
        "Собирай свою футбольную команду, "
        "участвуй в матчах и зарабатывай монеты!\n\n"
        "Нажми кнопку ниже, чтобы войти в игру.",
        reply_markup=reply_markup
    )

    await update.message.reply_text(
        "⚽ Добро пожаловать в FC DRAFT!\n\n"
        "Скоро здесь начнётся твой путь к футбольной команде мечты.\n\n"
        "Готовься собирать состав, побеждать и зарабатывать монеты!"
    )


async def run_bot():
    application = (
        Application.builder()
        .token(TOKEN)
        .build()
    )

    application.add_handler(
        CommandHandler("start", start)
    )

    await application.initialize()
    await application.updater.start_polling()
    await application.start()

    logging.info("FC DRAFT Telegram bot is running!")

    try:
        await asyncio.Event().wait()
    finally:
        await application.updater.stop()
        await application.stop()
        await application.shutdown()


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

    asyncio.run(run_bot())


