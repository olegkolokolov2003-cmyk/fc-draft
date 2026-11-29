
import os
import json
import asyncio
import psycopg
import threading
import logging
import hashlib
import hmac
import time

from urllib.parse import parse_qsl
from functools import wraps
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    WebAppInfo
)

from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes
)

from flask import (
    Flask,
    render_template,
    request,
    jsonify,
    session,
    redirect
)

logging.basicConfig(level=logging.INFO)

TOKEN = os.getenv("BOT_TOKEN")
CLUB_LEAGUES = {
    "real_madrid": "laliga",
    "barcelona": "laliga",
    "atletico_madrid": "laliga",
    "athletic_bilbao": "laliga",
    "real_betis": "laliga",
    "villarreal": "laliga",
    "real_sociedad": "laliga",
    "celta_vigo": "laliga",

    "manchester_city": "premier",
    "liverpool": "premier",
    "arsenal": "premier",
    "chelsea": "premier",
    "manchester_united": "premier",
    "newcastle": "premier",
    "tottenham": "premier",
    "fulham": "premier",
    "everton": "premier",
    "wolves": "premier",
    "west_ham": "premier",
    "brighton": "premier",

    "napoli": "seriea",
    "ac_milan": "seriea",
    "juventus": "seriea",
    "inter_milan": "seriea",
    "fiorentina": "seriea",
    "como": "seriea",
    "roma": "seriea",
    "bologna": "seriea",

    "bayern_munich": "bundesliga",
    "borussia_dortmund": "bundesliga",
    "bayer_leverkusen": "bundesliga",
    "wolfsburg": "bundesliga",
    "hoffenheim": "bundesliga",
    "rb_leipzig": "bundesliga",

    "psg": "ligue1",
    "monaco": "ligue1",
    "marseille": "ligue1",
    "lyon": "ligue1",

    "al_hilal": "saudi",
    "al_ahli": "saudi",

    "la_fc": "mls",
    "los_angeles_fc": "mls",
    "inter_miami": "mls",

    "galatasaray": "turkey",
    "fenerbahce": "turkey",

    "atletico_nacional": "colombia",
    "boca_juniors": "argentina",
    "newells_old_boys": "argentina",
    "flamengo": "brazil",
    "corinthians": "brazil",
    "benfica": "portugal",
    "psv": "eredivisie",
    "dynamo_moscow": "russia",
    "aston_villa": "premier",
    "al_nassr": "saudi",
    "al_ittihad": "saudi",
    "burnley": "championship",
    "leicester": "championship"
}
web_app = Flask(__name__)
web_app.config.update(
    SECRET_KEY=os.getenv("FLASK_SECRET_KEY"),
    SESSION_COOKIE_SECURE=True,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="None"
)
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("telegram_id"):
            return redirect("/")
        return view(*args, **kwargs)

    return wrapped


def verify_telegram_data(init_data):
    if not init_data or not TOKEN:
        return None

    try:
        data = dict(parse_qsl(init_data))
        received_hash = data.pop("hash", None)

        if not received_hash:
            return None

        auth_date = int(data.get("auth_date", "0"))

        if auth_date > time.time() + 30 or time.time() - auth_date > 86400:
            return None

        data_check_string = "\n".join(
            f"{key}={value}"
            for key, value in sorted(data.items())
        )

        secret_key = hmac.new(
            b"WebAppData",
            TOKEN.encode(),
            hashlib.sha256
        ).digest()

        calculated_hash = hmac.new(
            secret_key,
            data_check_string.encode(),
            hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(calculated_hash, received_hash):
            return None

        user = json.loads(data.get("user", "{}"))

        if not user.get("id"):
            return None

        return user

    except (ValueError, TypeError, json.JSONDecodeError):
        return None


def get_db_connection():
    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        raise RuntimeError("Не задан DATABASE_URL")

    return psycopg.connect(database_url, sslmode="require")


def init_db():
    with get_db_connection() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS game_users (
                telegram_id BIGINT PRIMARY KEY,
                username TEXT,
                coins INTEGER NOT NULL DEFAULT 0,
                total_wins INTEGER NOT NULL DEFAULT 0,
                total_matches INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS draft_sessions (
                id BIGSERIAL PRIMARY KEY,
                telegram_id BIGINT NOT NULL
                    REFERENCES game_users(telegram_id),
                status TEXT NOT NULL DEFAULT 'active',
                match_number INTEGER NOT NULL DEFAULT 1,
                squad JSONB NOT NULL DEFAULT '{}'::jsonb,
                chemistry_score INTEGER NOT NULL DEFAULT 0,
                reward_coins INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
        """)
        con.execute("""
            ALTER TABLE draft_sessions
            ADD COLUMN IF NOT EXISTS bench JSONB
            NOT NULL DEFAULT '[]'::jsonb
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS draft_matches (
                id BIGSERIAL PRIMARY KEY,
                draft_id BIGINT NOT NULL
                    REFERENCES draft_sessions(id),
                match_number INTEGER NOT NULL,
                user_goals INTEGER NOT NULL,
                opponent_goals INTEGER NOT NULL,
                result TEXT NOT NULL,
                created_at TIMESTAMPTZ DEFAULT NOW(),
                UNIQUE (draft_id, match_number)
            )
        """)


@web_app.post("/api/auth")
def api_auth():
    body = request.get_json(silent=True) or {}
    init_data = body.get("initData", "")

    user = verify_telegram_data(init_data)

    if not user:
        return jsonify({"error": "Ошибка авторизации Telegram"}), 401

    telegram_id = int(user["id"])

    session.clear()
    session["telegram_id"] = telegram_id

    username = user.get("username")

    with get_db_connection() as con:
        con.execute("""
            INSERT INTO game_users (telegram_id, username)
            VALUES (%s, %s)
            ON CONFLICT (telegram_id)
            DO UPDATE SET username = EXCLUDED.username
        """, (telegram_id, username))

        player = con.execute("""
            SELECT coins, total_wins, total_matches
            FROM game_users
            WHERE telegram_id = %s
        """, (telegram_id,)).fetchone()

    return jsonify({
        "success": True,
        "coins": player[0],
        "totalWins": player[1],
        "totalMatches": player[2]
    })


@web_app.post("/api/draft/start")
@login_required
def api_start_draft():
    telegram_id = session.get("telegram_id")

    with get_db_connection() as con:
        con.execute("""
            UPDATE draft_sessions
            SET status = 'abandoned'
            WHERE telegram_id = %s
              AND status = 'active'
        """, (telegram_id,))

        draft = con.execute("""
            INSERT INTO draft_sessions (telegram_id)
            VALUES (%s)
            RETURNING id
        """, (telegram_id,)).fetchone()

    return jsonify({
        "success": True,
        "draftId": draft[0]
    })


@web_app.post("/api/draft/save-squad")
@login_required

def api_save_squad():
    body = request.get_json(silent=True) or {}

    draft_id = body.get("draftId")
    squad = body.get("squad")
    bench = body.get("bench")
    formation = body.get("formation")

    if not isinstance(squad, dict) or len(squad) != 11:
        return jsonify({"error": "Некорректный основной состав"}), 400

    if not isinstance(bench, list) or len(bench) != 7:
        return jsonify({"error": "Нужно выбрать ровно 7 запасных"}), 400

    formations = {
        "4-3-3": [
            ["LW", "ST", "RW"],
            ["CM", "CM", "CM"],
            ["LB", "CB", "CB", "RB"],
            ["GK"]
        ],
        "4-4-2": [
            ["ST", "ST"],
            ["LM", "CM", "CM", "RM"],
            ["LB", "CB", "CB", "RB"],
            ["GK"]
        ],
        "4-2-3-1": [
            ["ST"],
            ["LAM", "CAM", "RAM"],
            ["CDM", "CDM"],
            ["LB", "CB", "CB", "RB"],
            ["GK"]
        ],
        "3-5-2": [
            ["ST", "ST"],
            ["LM", "CM", "CAM", "CM", "RM"],
            ["CB", "CB", "CB"],
            ["GK"]
        ]
    }

    if formation not in formations:
        return jsonify({"error": "Неизвестная схема"}), 400

    try:
        draft_id = int(draft_id)
        if draft_id <= 0:
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({"error": "Некорректный ID драфта"}), 400

    formation_rows = formations[formation]

    expected_slots = set()
    for row_index, row in enumerate(formation_rows):
        for position_index, position in enumerate(row):
            expected_slots.add(
                f"{position}_{row_index}_{position_index}"
            )

    if set(squad.keys()) != expected_slots:
        return jsonify({"error": "Позиции не соответствуют схеме"}), 400

    with open("players.json", "r", encoding="utf-8") as file:
        player_data = json.load(file)

    valid_players = {
        player["id"]: player
        for player in player_data["players"]
    }

    # Проверяем основных игроков
    selected_ids = []

    for selected_player in squad.values():
        if not isinstance(selected_player, dict):
            return jsonify({"error": "Некорректный игрок"}), 400

        player_id = selected_player.get("id")

        if not isinstance(player_id, str):
            return jsonify({"error": "Некорректный ID игрока"}), 400

        selected_ids.append(player_id)

    if len(set(selected_ids)) != 11:
        return jsonify({"error": "Игроки основного состава повторяются"}), 400

    if any(player_id not in valid_players for player_id in selected_ids):
        return jsonify({"error": "Неизвестный игрок"}), 400

    canonical_squad = {}

    for slot_key, selected_player in squad.items():
        player_id = selected_player["id"]
        position = slot_key.split("_")[0]
        real_player = valid_players[player_id]

        if position not in real_player["positions"]:
            return jsonify({"error": "Игрок не подходит для позиции"}), 400

        if (
            selected_player.get("name") != real_player["name"]
            or selected_player.get("rating") != real_player["rating"]
        ):
            return jsonify({"error": "Данные игрока изменены"}), 400

        canonical_player = dict(real_player)
        canonical_player["league"] = CLUB_LEAGUES.get(
            real_player["club"], "other"
        )
        canonical_squad[slot_key] = canonical_player

    # Категории запасных
    bench_categories = [
        {"GK"},
        {"LB", "RB", "CB", "LWB", "RWB"},
        {"LB", "RB", "CB", "LWB", "RWB"},
        {"CDM", "CM", "CAM", "LM", "RM", "LAM", "RAM"},
        {"CDM", "CM", "CAM", "LM", "RM", "LAM", "RAM"},
        {"ST", "CF", "LW", "RW", "LF", "RF"},
        {"ST", "CF", "LW", "RW", "LF", "RF"}
    ]

    canonical_bench = []

    for index, selected_player in enumerate(bench):
        if not isinstance(selected_player, dict):
            return jsonify({"error": "Некорректный запасной игрок"}), 400

        player_id = selected_player.get("id")

        if not isinstance(player_id, str) or player_id not in valid_players:
            return jsonify({"error": "Неизвестный запасной игрок"}), 400

        if player_id in selected_ids:
            return jsonify({"error": "Запасной уже есть в основном составе"}), 400

        selected_ids.append(player_id)

        real_player = valid_players[player_id]

        if not set(real_player["positions"]) & bench_categories[index]:
            return jsonify({"error": "Запасной не подходит для своей категории"}), 400

        if (
            selected_player.get("name") != real_player["name"]
            or selected_player.get("rating") != real_player["rating"]
        ):
            return jsonify({"error": "Данные запасного изменены"}), 400

        canonical_player = dict(real_player)
        canonical_player["league"] = CLUB_LEAGUES.get(
            real_player["club"], "other"
        )
        canonical_bench.append(canonical_player)

    if len(set(selected_ids)) != 18:
        return jsonify({"error": "В составе есть повторяющиеся игроки"}), 400

    # Рассчитываем сыгранность только для основных 11 игроков
    def chemistry_points(a, b):
        points = 0

        if a.get("club") and a["club"] == b.get("club"):
            points += 5

        if a.get("nation") and a["nation"] == b.get("nation"):
            points += 3

        if a.get("league") and a["league"] == b.get("league"):
            points += 2

        return points

    neighbors = {key: set() for key in canonical_squad}

    # Связи внутри линий
    for row_index, row in enumerate(formation_rows):
        for position_index in range(len(row) - 1):
            a = f"{row[position_index]}_{row_index}_{position_index}"
            b = f"{row[position_index + 1]}_{row_index}_{position_index + 1}"

            neighbors[a].add(b)
            neighbors[b].add(a)

    # Связи между соседними линиями
    for row_index in range(len(formation_rows) - 1):
        current_row = formation_rows[row_index]
        next_row = formation_rows[row_index + 1]

        current_keys = [
            f"{position}_{row_index}_{i}"
            for i, position in enumerate(current_row)
        ]

        next_keys = [
            f"{position}_{row_index + 1}_{i}"
            for i, position in enumerate(next_row)
        ]

        current_x = {
            key: i - (len(current_keys) - 1) / 2
            for i, key in enumerate(current_keys)
        }

        next_x = {
            key: i - (len(next_keys) - 1) / 2
            for i, key in enumerate(next_keys)
        }

        for key in current_keys:
            nearest = min(
                next_keys,
                key=lambda other: abs(current_x[key] - next_x[other])
            )
            neighbors[key].add(nearest)
            neighbors[nearest].add(key)

        for key in next_keys:
            nearest = min(
                current_keys,
                key=lambda other: abs(next_x[key] - current_x[other])
            )
            neighbors[key].add(nearest)
            neighbors[nearest].add(key)

    total_best_points = 0

    for key, player in canonical_squad.items():
        best_points = 0

        for neighbor_key in neighbors[key]:
            points = chemistry_points(
                player,
                canonical_squad[neighbor_key]
            )
            best_points = max(best_points, points)

        total_best_points += best_points

    chemistry_score = int(total_best_points / 110 * 100 + 0.5)

    # Сохраняем 11 основных и 7 запасных
    telegram_id = session.get("telegram_id")

    with get_db_connection() as con:
        result = con.execute("""
            UPDATE draft_sessions
            SET squad = %s::jsonb,
                bench = %s::jsonb,
                chemistry_score = %s
            WHERE id = %s
              AND telegram_id = %s
              AND status = 'active'
            RETURNING id
        """, (
            json.dumps(canonical_squad),
            json.dumps(canonical_bench),
            chemistry_score,
            draft_id,
            telegram_id
        )).fetchone()

    if not result:
        return jsonify({"error": "Активный драфт не найден"}), 404

    return jsonify({
        "success": True,
        "chemistryScore": chemistry_score
    })


@web_app.get("/")
def home():
    return render_template("index.html")


@web_app.get("/draft")
@login_required
def draft_page():
    return render_template("draft.html")


@web_app.get("/players")
@login_required
def players_page():
    with open("players.json", "r", encoding="utf-8") as file:
        player_data = json.load(file)

    players = player_data["players"]

    for player in players:
        player["league"] = CLUB_LEAGUES.get(
            player["club"],
            "other"
        )

    return render_template("players.html", players=players)


@web_app.get("/team")
@login_required
def team_page():
    return render_template("team.html")


@web_app.get("/match")
@login_required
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

    init_db()

    web_thread = threading.Thread(target=run_web, daemon=True)
    web_thread.start()

    asyncio.run(run_bot())


