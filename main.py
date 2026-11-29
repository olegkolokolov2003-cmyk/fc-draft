
import os
import json
import asyncio
import psycopg
import threading
import logging
import hashlib
import hmac
import time
import random
import math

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
    "aston_villa": "premier",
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
    "al_nassr": "saudi",
    "al_ittihad": "saudi",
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
    "burnley": "championship",
    "leicester": "championship"
}

OPPONENTS = {
    1: {"name": "ACADEMY FC", "rating": 76},
    2: {"name": "UNITED FC", "rating": 78},
    3: {"name": "ROYAL FC", "rating": 81},
    4: {"name": "ELITE FC", "rating": 84},
    5: {"name": "CHAMPIONS FC", "rating": 87}
}

MATCH_REWARDS = {
    1: 100,
    2: 150,
    3: 200,
    4: 250,
    5: 500
}

PACKS = {
    "bronze": {
        "id": "bronze",
        "name": "Bronze Pack",
        "cost": 250,
        "minRating": 75,
        "count": 3
    },
    "gold": {
        "id": "gold",
        "name": "Gold Pack",
        "cost": 700,
        "minRating": 82,
        "count": 3
    },
    "elite": {
        "id": "elite",
        "name": "Elite Pack",
        "cost": 1500,
        "minRating": 86,
        "count": 3
    }
}

DAILY_REWARDS = {
    1: 100,
    2: 125,
    3: 150,
    4: 175,
    5: 200,
    6: 250,
    7: 500
}


web_app = Flask(__name__)

web_app.config.update(
    SECRET_KEY=os.getenv("FLASK_SECRET_KEY"),
    SESSION_COOKIE_SECURE=True,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="None"
)


# --------------------------------------------------
# АВТОРИЗАЦИЯ
# --------------------------------------------------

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


# --------------------------------------------------
# БАЗА ДАННЫХ
# --------------------------------------------------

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
                bench JSONB NOT NULL DEFAULT '[]'::jsonb,
                formation TEXT,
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
            ALTER TABLE draft_sessions
            ADD COLUMN IF NOT EXISTS formation TEXT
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

        con.execute("""
            ALTER TABLE draft_matches
            ADD COLUMN IF NOT EXISTS opponent_name TEXT
        """)

        con.execute("""
            ALTER TABLE draft_matches
            ADD COLUMN IF NOT EXISTS opponent_rating INTEGER
        """)

        con.execute("""
            ALTER TABLE draft_matches
            ADD COLUMN IF NOT EXISTS method TEXT
        """)

        con.execute("""
            ALTER TABLE draft_matches
            ADD COLUMN IF NOT EXISTS user_penalties INTEGER
        """)

        con.execute("""
            ALTER TABLE draft_matches
            ADD COLUMN IF NOT EXISTS opponent_penalties INTEGER
        """)

        con.execute("""
            ALTER TABLE draft_matches
            ADD COLUMN IF NOT EXISTS events JSONB
            NOT NULL DEFAULT '[]'::jsonb
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS player_collection (
                id BIGSERIAL PRIMARY KEY,
                telegram_id BIGINT NOT NULL
                    REFERENCES game_users(telegram_id),
                player_id TEXT NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 1,
                acquired_at TIMESTAMPTZ DEFAULT NOW(),
                updated_at TIMESTAMPTZ DEFAULT NOW(),
                source TEXT DEFAULT 'pack',
                UNIQUE (telegram_id, player_id)
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS pack_openings (
                id BIGSERIAL PRIMARY KEY,
                telegram_id BIGINT NOT NULL
                    REFERENCES game_users(telegram_id),
                pack_type TEXT NOT NULL,
                cost INTEGER NOT NULL,
                players JSONB NOT NULL,
                request_id TEXT,
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
        """)

        con.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
            pack_openings_request_unique
            ON pack_openings (telegram_id, request_id)
            WHERE request_id IS NOT NULL
        """)

        # Ежедневные награды
        con.execute("""
            CREATE TABLE IF NOT EXISTS daily_rewards (
                telegram_id BIGINT PRIMARY KEY
                    REFERENCES game_users(telegram_id),
                last_claim_date DATE,
                streak INTEGER NOT NULL DEFAULT 0,
                total_claims INTEGER NOT NULL DEFAULT 0,
                updated_at TIMESTAMPTZ DEFAULT NOW()
            )
        """)


# --------------------------------------------------
# КАТАЛОГ ИГРОКОВ
# --------------------------------------------------

def load_player_catalog():
    with open("players.json", "r", encoding="utf-8") as file:
        player_data = json.load(file)

    players = player_data.get("players", [])

    for player in players:
        player["league"] = CLUB_LEAGUES.get(
            player.get("club"),
            "other"
        )

    return players


def public_player_data(player):
    return {
        "id": player["id"],
        "name": player["name"],
        "rating": int(player["rating"]),
        "positions": player.get("positions", []),
        "nation": player.get("nation"),
        "club": player.get("club"),
        "league": player.get("league", "other"),
        "era": player.get("era")
    }


# --------------------------------------------------
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ МАТЧА
# --------------------------------------------------

def generate_goals(expected):
    limit = math.exp(-expected)
    probability = 1
    goals = 0

    while probability > limit:
        goals += 1
        probability *= random.random()

    return goals - 1


def generate_match_events(
    start_minute,
    end_minute,
    user_expected,
    opponent_expected
):
    events = []

    user_goals = generate_goals(user_expected)
    opponent_goals = generate_goals(opponent_expected)

    for _ in range(user_goals):
        events.append({
            "minute": random.randint(start_minute, end_minute),
            "team": "user",
            "icon": "⚽",
            "text": "ГОЛ! Твоя команда забивает!"
        })

    for _ in range(opponent_goals):
        events.append({
            "minute": random.randint(start_minute, end_minute),
            "team": "opponent",
            "icon": "⚽",
            "text": "Гол соперника."
        })

    events.sort(key=lambda event: event["minute"])

    return user_goals, opponent_goals, events


def generate_penalties():
    user_score = 0
    opponent_score = 0
    user_kicks = 0
    opponent_kicks = 0
    events = []

    for _ in range(5):
        user_scored = random.random() < 0.76
        opponent_scored = random.random() < 0.76

        user_kicks += 1
        opponent_kicks += 1

        if user_scored:
            user_score += 1

        if opponent_scored:
            opponent_score += 1

        events.append({
            "minute": "П",
            "team": "user",
            "icon": "⚽" if user_scored else "❌",
            "text": (
                "Твоя команда забивает пенальти."
                if user_scored
                else "Твоя команда не забивает пенальти."
            )
        })

        events.append({
            "minute": "П",
            "team": "opponent",
            "icon": "⚽" if opponent_scored else "❌",
            "text": (
                "Соперник забивает пенальти."
                if opponent_scored
                else "Соперник не забивает пенальти."
            )
        })

        remaining = 5 - user_kicks

        if user_score > opponent_score + remaining:
            break

        if opponent_score > user_score + remaining:
            break

    while user_score == opponent_score:
        user_scored = random.random() < 0.76
        opponent_scored = random.random() < 0.76

        if user_scored:
            user_score += 1

        if opponent_scored:
            opponent_score += 1

        events.append({
            "minute": "П",
            "team": "user",
            "icon": "⚽" if user_scored else "❌",
            "text": (
                "Точная реализация пенальти."
                if user_scored
                else "Промах с пенальти."
            )
        })

        events.append({
            "minute": "П",
            "team": "opponent",
            "icon": "⚽" if opponent_scored else "❌",
            "text": (
                "Соперник реализует пенальти."
                if opponent_scored
                else "Соперник промахивается."
            )
        })

    return user_score, opponent_score, events


def simulate_match(user_rating, opponent_rating):
    difference = user_rating - opponent_rating

    user_expected = max(
        0.25,
        min(2.8, 1.2 + difference * 0.045)
    )

    opponent_expected = max(
        0.25,
        min(2.8, 1.2 - difference * 0.045)
    )

    user_goals = 0
    opponent_goals = 0
    events = []

    u, o, first_events = generate_match_events(
        1, 45,
        user_expected / 2,
        opponent_expected / 2
    )

    user_goals += u
    opponent_goals += o
    events.extend(first_events)

    events.append({
        "minute": 45,
        "team": "system",
        "icon": "⏸️",
        "text": "Перерыв. Команды отправляются в раздевалки."
    })

    u, o, second_events = generate_match_events(
        46, 90,
        user_expected / 2,
        opponent_expected / 2
    )

    user_goals += u
    opponent_goals += o
    events.extend(second_events)

    events.append({
        "minute": 90,
        "team": "system",
        "icon": "⏱️",
        "text": "Основное время завершено."
    })

    method = "regular"
    user_penalties = None
    opponent_penalties = None

    if user_goals == opponent_goals:
        method = "extra"

        events.append({
            "minute": 90,
            "team": "system",
            "icon": "⏱️",
            "text": "Назначено дополнительное время."
        })

        u, o, extra_events = generate_match_events(
            91, 120,
            user_expected * 0.28,
            opponent_expected * 0.28
        )

        user_goals += u
        opponent_goals += o
        events.extend(extra_events)

        events.append({
            "minute": 120,
            "team": "system",
            "icon": "⏱️",
            "text": "Дополнительное время завершено."
        })

    if user_goals == opponent_goals:
        method = "penalties"

        events.append({
            "minute": 120,
            "team": "system",
            "icon": "🥅",
            "text": "Победителя определит серия пенальти."
        })

        user_penalties, opponent_penalties, penalty_events = (
            generate_penalties()
        )

        events.extend(penalty_events)

    if method == "penalties":
        won = user_penalties > opponent_penalties
    else:
        won = user_goals > opponent_goals

    return {
        "userGoals": user_goals,
        "opponentGoals": opponent_goals,
        "userPenalties": user_penalties,
        "opponentPenalties": opponent_penalties,
        "method": method,
        "won": won,
        "events": events
    }


# --------------------------------------------------
# АВТОРИЗАЦИЯ ИГРОКА
# --------------------------------------------------

@web_app.post("/api/auth")
def api_auth():
    body = request.get_json(silent=True) or {}
    init_data = body.get("initData", "")

    user = verify_telegram_data(init_data)

    if not user:
        return jsonify({
            "error": "Ошибка авторизации Telegram"
        }), 401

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


# --------------------------------------------------
# ЕЖЕДНЕВНАЯ НАГРАДА
# --------------------------------------------------

@web_app.get("/api/daily-reward")
@login_required
def api_daily_reward():
    telegram_id = session.get("telegram_id")

    with get_db_connection() as con:
        today, yesterday = con.execute("""
            SELECT CURRENT_DATE, CURRENT_DATE - 1
        """).fetchone()

        reward_data = con.execute("""
            SELECT last_claim_date, streak, total_claims
            FROM daily_rewards
            WHERE telegram_id = %s
        """, (telegram_id,)).fetchone()

        account = con.execute("""
            SELECT coins
            FROM game_users
            WHERE telegram_id = %s
        """, (telegram_id,)).fetchone()

    if not account:
        return jsonify({"error": "Игрок не найден"}), 404

    last_date = reward_data[0] if reward_data else None
    streak = reward_data[1] if reward_data else 0
    total_claims = reward_data[2] if reward_data else 0

    claimed_today = last_date == today

    if claimed_today:
        next_streak = streak % 7 + 1
        reward_today = 0
        display_streak = streak
    elif last_date == yesterday:
        next_streak = streak % 7 + 1
        reward_today = DAILY_REWARDS[next_streak]
        display_streak = streak
    else:
        next_streak = 1
        reward_today = DAILY_REWARDS[1]
        display_streak = 0

    return jsonify({
        "success": True,
        "claimedToday": claimed_today,
        "canClaim": not claimed_today,
        "streak": display_streak,
        "nextStreak": next_streak,
        "reward": reward_today,
        "nextReward": DAILY_REWARDS[next_streak],
        "totalClaims": total_claims,
        "coins": account[0],
        "rewards": DAILY_REWARDS
    })


@web_app.post("/api/daily-reward/claim")
@login_required
def api_claim_daily_reward():
    telegram_id = session.get("telegram_id")

    with get_db_connection() as con:
        # Блокировка аккаунта не позволяет двум параллельным
        # запросам одновременно начислить награду.
        account = con.execute("""
            SELECT coins
            FROM game_users
            WHERE telegram_id = %s
            FOR UPDATE
        """, (telegram_id,)).fetchone()

        if not account:
            return jsonify({
                "error": "Игрок не найден"
            }), 404

        con.execute("""
            INSERT INTO daily_rewards (telegram_id)
            VALUES (%s)
            ON CONFLICT (telegram_id) DO NOTHING
        """, (telegram_id,))

        reward_data = con.execute("""
            SELECT last_claim_date, streak, total_claims
            FROM daily_rewards
            WHERE telegram_id = %s
            FOR UPDATE
        """, (telegram_id,)).fetchone()

        today, yesterday = con.execute("""
            SELECT CURRENT_DATE, CURRENT_DATE - 1
        """).fetchone()

        last_date = reward_data[0]
        old_streak = reward_data[1]
        total_claims = reward_data[2]

        if last_date == today:
            return jsonify({
                "success": True,
                "alreadyClaimed": True,
                "message": "Награда за сегодня уже получена",
                "streak": old_streak,
                "coins": account[0],
                "totalClaims": total_claims
            })

        if last_date == yesterday:
            streak = old_streak % 7 + 1
        else:
            streak = 1

        reward = DAILY_REWARDS[streak]
        new_balance = account[0] + reward

        con.execute("""
            UPDATE game_users
            SET coins = %s
            WHERE telegram_id = %s
        """, (new_balance, telegram_id))

        con.execute("""
            UPDATE daily_rewards
            SET last_claim_date = CURRENT_DATE,
                streak = %s,
                total_claims = total_claims + 1,
                updated_at = NOW()
            WHERE telegram_id = %s
        """, (streak, telegram_id))

    next_streak = streak % 7 + 1

    return jsonify({
        "success": True,
        "alreadyClaimed": False,
        "reward": reward,
        "coins": new_balance,
        "streak": streak,
        "totalClaims": total_claims + 1,
        "nextReward": DAILY_REWARDS[next_streak]
    })


# --------------------------------------------------
# ПРОФИЛЬ ИГРОКА
# --------------------------------------------------

@web_app.get("/api/profile")
@login_required
def api_profile():
    telegram_id = session.get("telegram_id")

    with get_db_connection() as con:
        player = con.execute("""
            SELECT username, coins, total_wins, total_matches
            FROM game_users
            WHERE telegram_id = %s
        """, (telegram_id,)).fetchone()

        collection = con.execute("""
            SELECT COALESCE(SUM(quantity), 0)
            FROM player_collection
            WHERE telegram_id = %s
        """, (telegram_id,)).fetchone()

        completed_drafts = con.execute("""
            SELECT COUNT(*)
            FROM draft_sessions
            WHERE telegram_id = %s
              AND status = 'completed'
        """, (telegram_id,)).fetchone()

    if not player:
        return jsonify({"error": "Игрок не найден"}), 404

    return jsonify({
        "success": True,
        "username": player[0] or "Игрок",
        "coins": player[1],
        "totalWins": player[2],
        "totalMatches": player[3],
        "collectionCount": collection[0],
        "completedDrafts": completed_drafts[0]
    })


# --------------------------------------------------
# МАГАЗИН: СПИСОК ПАКОВ
# --------------------------------------------------

@web_app.get("/api/shop/packs")
@login_required
def api_shop_packs():
    telegram_id = session.get("telegram_id")

    with get_db_connection() as con:
        player = con.execute("""
            SELECT coins
            FROM game_users
            WHERE telegram_id = %s
        """, (telegram_id,)).fetchone()

    if not player:
        return jsonify({"error": "Игрок не найден"}), 404

    return jsonify({
        "success": True,
        "coins": player[0],
        "packs": list(PACKS.values())
    })


# --------------------------------------------------
# МАГАЗИН: ОТКРЫТИЕ ПАКА
# --------------------------------------------------

@web_app.post("/api/shop/open")
@login_required
def api_open_pack():
    telegram_id = session.get("telegram_id")
    body = request.get_json(silent=True) or {}

    pack_type = body.get("packType")
    request_id = body.get("requestId")

    pack = PACKS.get(pack_type)

    if not pack:
        return jsonify({
            "error": "Неизвестный тип пака"
        }), 400

    if request_id is not None:
        if (
            not isinstance(request_id, str)
            or not request_id.strip()
            or len(request_id) > 100
        ):
            return jsonify({
                "error": "Некорректный идентификатор запроса"
            }), 400

    try:
        catalog = load_player_catalog()
    except (OSError, json.JSONDecodeError):
        logging.exception("Не удалось загрузить players.json")
        return jsonify({
            "error": "Не удалось загрузить каталог игроков"
        }), 500

    candidates = [
        player for player in catalog
        if int(player.get("rating", 0)) >= pack["minRating"]
    ]

    if len(candidates) < pack["count"]:
        return jsonify({
            "error": "Недостаточно игроков для открытия пака"
        }), 500

    with get_db_connection() as con:
        account = con.execute("""
            SELECT coins
            FROM game_users
            WHERE telegram_id = %s
            FOR UPDATE
        """, (telegram_id,)).fetchone()

        if not account:
            return jsonify({
                "error": "Игрок не найден"
            }), 404

        current_coins = account[0]

        if request_id:
            previous = con.execute("""
                SELECT pack_type, players
                FROM pack_openings
                WHERE telegram_id = %s
                  AND request_id = %s
            """, (telegram_id, request_id)).fetchone()

            if previous:
                if previous[0] != pack_type:
                    return jsonify({
                        "error": "Идентификатор уже использован"
                    }), 409

                return jsonify({
                    "success": True,
                    "alreadyOpened": True,
                    "packType": pack_type,
                    "coins": current_coins,
                    "cards": previous[1]
                })

        if current_coins < pack["cost"]:
            return jsonify({
                "error": "Недостаточно монет",
                "coins": current_coins,
                "required": pack["cost"]
            }), 400

        selected_players = random.sample(
            candidates,
            pack["count"]
        )

        cards = [
            public_player_data(player)
            for player in selected_players
        ]

        new_balance = current_coins - pack["cost"]

        con.execute("""
            UPDATE game_users
            SET coins = %s
            WHERE telegram_id = %s
        """, (new_balance, telegram_id))

        for card in cards:
            con.execute("""
                INSERT INTO player_collection (
                    telegram_id,
                    player_id,
                    quantity,
                    source
                )
                VALUES (%s, %s, 1, 'pack')
                ON CONFLICT (telegram_id, player_id)
                DO UPDATE SET
                    quantity = player_collection.quantity + 1,
                    updated_at = NOW()
            """, (telegram_id, card["id"]))

        con.execute("""
            INSERT INTO pack_openings (
                telegram_id,
                pack_type,
                cost,
                players,
                request_id
            )
            VALUES (%s, %s, %s, %s::jsonb, %s)
        """, (
            telegram_id,
            pack_type,
            pack["cost"],
            json.dumps(cards, ensure_ascii=False),
            request_id
        ))

    return jsonify({
        "success": True,
        "alreadyOpened": False,
        "packType": pack_type,
        "coins": new_balance,
        "cards": cards
    })


# --------------------------------------------------
# КОЛЛЕКЦИЯ ИГРОКА
# --------------------------------------------------

@web_app.get("/api/collection")
@login_required
def api_collection():
    telegram_id = session.get("telegram_id")

    try:
        catalog = load_player_catalog()
    except (OSError, json.JSONDecodeError):
        logging.exception("Не удалось загрузить players.json")
        return jsonify({
            "error": "Не удалось загрузить каталог игроков"
        }), 500

    players_by_id = {
        player["id"]: player
        for player in catalog
    }

    with get_db_connection() as con:
        rows = con.execute("""
            SELECT player_id, quantity, acquired_at, source
            FROM player_collection
            WHERE telegram_id = %s
            ORDER BY updated_at DESC
        """, (telegram_id,)).fetchall()

        account = con.execute("""
            SELECT coins
            FROM game_users
            WHERE telegram_id = %s
        """, (telegram_id,)).fetchone()

    collection = []

    for row in rows:
        player_id = row[0]
        player = players_by_id.get(player_id)

        if not player:
            continue

        card = public_player_data(player)
        card["playerId"] = player_id
        card["quantity"] = row[1]
        card["acquiredAt"] = (
            row[2].isoformat() if row[2] else None
        )
        card["source"] = row[3]

        collection.append(card)

    return jsonify({
        "success": True,
        "coins": account[0] if account else 0,
        "count": sum(card["quantity"] for card in collection),
        "uniqueCount": len(collection),
        "players": collection
    })


# --------------------------------------------------
# РЕЙТИНГ ИГРОКОВ
# --------------------------------------------------

@web_app.get("/api/leaderboard")
@login_required
def api_leaderboard():
    telegram_id = session.get("telegram_id")

    with get_db_connection() as con:
        rows = con.execute("""
            SELECT
                telegram_id,
                username,
                total_wins,
                total_matches,
                coins
            FROM game_users
            ORDER BY
                total_wins DESC,
                coins DESC,
                total_matches ASC
            LIMIT 50
        """).fetchall()

    leaderboard = []

    for index, row in enumerate(rows, start=1):
        leaderboard.append({
            "place": index,
            "username": row[1] or "Игрок",
            "wins": row[2],
            "matches": row[3],
            "coins": row[4],
            "isMe": row[0] == telegram_id
        })

    return jsonify({
        "success": True,
        "players": leaderboard
    })


# --------------------------------------------------
# СОЗДАНИЕ НОВОГО ДРАФТА
# --------------------------------------------------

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


# --------------------------------------------------
# СОХРАНЕНИЕ СОСТАВА
# --------------------------------------------------

@web_app.post("/api/draft/save-squad")
@login_required
def api_save_squad():
    body = request.get_json(silent=True) or {}

    draft_id = body.get("draftId")
    squad = body.get("squad")
    bench = body.get("bench")
    formation = body.get("formation")

    if not isinstance(squad, dict) or len(squad) != 11:
        return jsonify({
            "error": "Некорректный основной состав"
        }), 400

    if not isinstance(bench, list) or len(bench) != 7:
        return jsonify({
            "error": "Нужно выбрать ровно 7 запасных"
        }), 400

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
        return jsonify({
            "error": "Неизвестная схема"
        }), 400

    try:
        draft_id = int(draft_id)
        if draft_id <= 0:
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({
            "error": "Некорректный ID драфта"
        }), 400

    formation_rows = formations[formation]
    expected_slots = set()

    for row_index, row in enumerate(formation_rows):
        for position_index, position in enumerate(row):
            expected_slots.add(
                f"{position}_{row_index}_{position_index}"
            )

    if set(squad.keys()) != expected_slots:
        return jsonify({
            "error": "Позиции не соответствуют схеме"
        }), 400

    try:
        player_data = load_player_catalog()
    except (OSError, json.JSONDecodeError):
        return jsonify({
            "error": "Не удалось загрузить игроков"
        }), 500

    valid_players = {
        player["id"]: player
        for player in player_data
    }

    selected_ids = []

    for selected_player in squad.values():
        if not isinstance(selected_player, dict):
            return jsonify({
                "error": "Некорректный игрок"
            }), 400

        player_id = selected_player.get("id")

        if not isinstance(player_id, str):
            return jsonify({
                "error": "Некорректный ID игрока"
            }), 400

        selected_ids.append(player_id)

    if len(set(selected_ids)) != 11:
        return jsonify({
            "error": "Игроки основного состава повторяются"
        }), 400

    if any(player_id not in valid_players for player_id in selected_ids):
        return jsonify({
            "error": "Неизвестный игрок"
        }), 400

    canonical_squad = {}

    for slot_key, selected_player in squad.items():
        player_id = selected_player["id"]
        position = slot_key.split("_")[0]
        real_player = valid_players[player_id]

        if position not in real_player["positions"]:
            return jsonify({
                "error": "Игрок не подходит для позиции"
            }), 400

        if (
            selected_player.get("name") != real_player["name"]
            or selected_player.get("rating") != real_player["rating"]
        ):
            return jsonify({
                "error": "Данные игрока изменены"
            }), 400

        canonical_squad[slot_key] = dict(real_player)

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
            return jsonify({
                "error": "Некорректный запасной игрок"
            }), 400

        player_id = selected_player.get("id")

        if not isinstance(player_id, str) or player_id not in valid_players:
            return jsonify({
                "error": "Неизвестный запасной игрок"
            }), 400

        if player_id in selected_ids:
            return jsonify({
                "error": "Запасной уже есть в основном составе"
            }), 400

        selected_ids.append(player_id)
        real_player = valid_players[player_id]

        if not set(real_player["positions"]) & bench_categories[index]:
            return jsonify({
                "error": "Запасной не подходит для своей категории"
            }), 400

        if (
            selected_player.get("name") != real_player["name"]
            or selected_player.get("rating") != real_player["rating"]
        ):
            return jsonify({
                "error": "Данные запасного изменены"
            }), 400

        canonical_bench.append(dict(real_player))

    if len(set(selected_ids)) != 18:
        return jsonify({
            "error": "В составе есть повторяющиеся игроки"
        }), 400

    def chemistry_points(a, b):
        points = 0

        if a.get("club") and a["club"] == b.get("club"):
            points += 5

        if a.get("nation") and a["nation"] == b.get("nation"):
            points += 3

        if a.get("league") and a["league"] == b.get("league"):
            points += 2

        return points

    neighbors = {
        key: set()
        for key in canonical_squad
    }

    for row_index, row in enumerate(formation_rows):
        for position_index in range(len(row) - 1):
            a = f"{row[position_index]}_{row_index}_{position_index}"
            b = f"{row[position_index + 1]}_{row_index}_{position_index + 1}"

            neighbors[a].add(b)
            neighbors[b].add(a)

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
                key=lambda other: abs(
                    current_x[key] - next_x[other]
                )
            )
            neighbors[key].add(nearest)
            neighbors[nearest].add(key)

        for key in next_keys:
            nearest = min(
                current_keys,
                key=lambda other: abs(
                    next_x[key] - current_x[other]
                )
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

    chemistry_score = int(
        total_best_points / 110 * 100 + 0.5
    )

    telegram_id = session.get("telegram_id")

    with get_db_connection() as con:
        result = con.execute("""
            UPDATE draft_sessions
            SET squad = %s::jsonb,
                bench = %s::jsonb,
                formation = %s,
                chemistry_score = %s
            WHERE id = %s
              AND telegram_id = %s
              AND status = 'active'
            RETURNING id
        """, (
            json.dumps(canonical_squad),
            json.dumps(canonical_bench),
            formation,
            chemistry_score,
            draft_id,
            telegram_id
        )).fetchone()

    if not result:
        return jsonify({
            "error": "Активный драфт не найден"
        }), 404

    return jsonify({
        "success": True,
        "chemistryScore": chemistry_score
    })


# --------------------------------------------------
# ИНФОРМАЦИЯ О ТЕКУЩЕМ МАТЧЕ
# --------------------------------------------------

@web_app.get("/api/match/state")
@login_required
def api_match_state():
    telegram_id = session.get("telegram_id")

    with get_db_connection() as con:
        draft = con.execute("""
            SELECT id, status, match_number, squad,
                   chemistry_score, reward_coins
            FROM draft_sessions
            WHERE telegram_id = %s
              AND status = 'active'
            ORDER BY id DESC
            LIMIT 1
        """, (telegram_id,)).fetchone()

        if not draft:
            return jsonify({
                "error": "Активный драфт не найден"
            }), 404

        draft_id = draft[0]
        match_number = draft[2]

        if not draft[3] or len(draft[3]) != 11:
            return jsonify({
                "error": "Сначала сохрани основной состав"
            }), 400

        opponent = OPPONENTS.get(match_number)

        if not opponent:
            return jsonify({
                "error": "Все матчи серии завершены"
            }), 400

        matches = con.execute("""
            SELECT match_number, opponent_name,
                   opponent_rating, user_goals,
                   opponent_goals, result, method,
                   user_penalties, opponent_penalties
            FROM draft_matches
            WHERE draft_id = %s
            ORDER BY match_number
        """, (draft_id,)).fetchall()

    players = list(draft[3].values())

    average_rating = (
        sum(int(player.get("rating", 0)) for player in players) / len(players)
        if players else 0
    )

    team_rating = round(
        average_rating * 0.8 + draft[4] * 0.2
    )

    history = []

    for match in matches:
        history.append({
            "matchNumber": match[0],
            "opponent": match[1],
            "opponentRating": match[2],
            "userGoals": match[3],
            "opponentGoals": match[4],
            "result": match[5],
            "method": match[6],
            "userPenalties": match[7],
            "opponentPenalties": match[8]
        })

    return jsonify({
        "success": True,
        "draftId": draft_id,
        "status": draft[1],
        "matchNumber": match_number,
        "totalMatches": 5,
        "userRating": team_rating,
        "chemistryScore": draft[4],
        "opponent": opponent,
        "rewardCoins": draft[5],
        "history": history
    })


# --------------------------------------------------
# ПРОВЕДЕНИЕ МАТЧА И СОХРАНЕНИЕ РЕЗУЛЬТАТА
# --------------------------------------------------

@web_app.post("/api/match/play")
@login_required
def api_play_match():
    telegram_id = session.get("telegram_id")

    with get_db_connection() as con:
        draft = con.execute("""
            SELECT id, match_number, squad,
                   chemistry_score, reward_coins
            FROM draft_sessions
            WHERE telegram_id = %s
              AND status = 'active'
            ORDER BY id DESC
            LIMIT 1
            FOR UPDATE
        """, (telegram_id,)).fetchone()

        if not draft:
            return jsonify({
                "error": "Активный драфт не найден"
            }), 404

        draft_id = draft[0]
        match_number = draft[1]
        squad = draft[2]
        chemistry_score = draft[3]

        if not squad or len(squad) != 11:
            return jsonify({
                "error": "Сначала сохрани состав из 11 игроков"
            }), 400

        opponent = OPPONENTS.get(match_number)

        if not opponent:
            return jsonify({
                "error": "Все матчи серии уже завершены"
            }), 400

        existing = con.execute("""
            SELECT id
            FROM draft_matches
            WHERE draft_id = %s
              AND match_number = %s
        """, (draft_id, match_number)).fetchone()

        if existing:
            return jsonify({
                "error": "Этот матч уже сыгран"
            }), 409

        players = list(squad.values())

        average_rating = (
            sum(
                int(player.get("rating", 0))
                for player in players
            ) / len(players)
        )

        user_rating = round(
            average_rating * 0.8 + chemistry_score * 0.2
        )

        result = simulate_match(
            user_rating,
            opponent["rating"]
        )

        won = result["won"]

        if won:
            result_name = "win"
            reward = MATCH_REWARDS[match_number]
            new_reward_total = draft[4] + reward

            if match_number == 5:
                new_status = "completed"
                next_match = 5
            else:
                new_status = "active"
                next_match = match_number + 1
        else:
            result_name = "loss"
            reward = 0
            new_reward_total = draft[4]
            new_status = "lost"
            next_match = match_number

        con.execute("""
            INSERT INTO draft_matches (
                draft_id,
                match_number,
                user_goals,
                opponent_goals,
                result,
                opponent_name,
                opponent_rating,
                method,
                user_penalties,
                opponent_penalties,
                events
            )
            VALUES (
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s::jsonb
            )
        """, (
            draft_id,
            match_number,
            result["userGoals"],
            result["opponentGoals"],
            result_name,
            opponent["name"],
            opponent["rating"],
            result["method"],
            result["userPenalties"],
            result["opponentPenalties"],
            json.dumps(result["events"], ensure_ascii=False)
        ))

        con.execute("""
            UPDATE draft_sessions
            SET status = %s,
                match_number = %s,
                reward_coins = %s
            WHERE id = %s
        """, (
            new_status,
            next_match,
            new_reward_total,
            draft_id
        ))

        con.execute("""
            UPDATE game_users
            SET coins = coins + %s,
                total_wins = total_wins + %s,
                total_matches = total_matches + 1
            WHERE telegram_id = %s
        """, (
            reward,
            1 if won else 0,
            telegram_id
        ))

        balance = con.execute("""
            SELECT coins
            FROM game_users
            WHERE telegram_id = %s
        """, (telegram_id,)).fetchone()

        current_coins = balance[0] if balance else 0

    return jsonify({
        "success": True,
        "matchNumber": match_number,
        "opponent": opponent,
        "userRating": user_rating,
        "userGoals": result["userGoals"],
        "opponentGoals": result["opponentGoals"],
        "method": result["method"],
        "userPenalties": result["userPenalties"],
        "opponentPenalties": result["opponentPenalties"],
        "won": won,
        "reward": reward,
        "totalReward": new_reward_total,
        "coins": current_coins,
        "nextMatch": next_match,
        "draftStatus": new_status,
        "events": result["events"]
    })


# --------------------------------------------------
# СТРАНИЦЫ
# --------------------------------------------------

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
    try:
        players = load_player_catalog()
    except (OSError, json.JSONDecodeError):
        return "Не удалось загрузить игроков", 500

    return render_template(
        "players.html",
        players=players
    )


@web_app.get("/team")
@login_required
def team_page():
    return render_template("team.html")


@web_app.get("/match")
@login_required
def match_page():
    return render_template("match.html")


# --------------------------------------------------
# TELEGRAM-БОТ
# --------------------------------------------------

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


# --------------------------------------------------
# ЗАПУСК ПРИЛОЖЕНИЯ
# --------------------------------------------------

def run_web():
    port = int(os.environ.get("PORT", 10000))

    web_app.run(
        host="0.0.0.0",
        port=port
    )


if __name__ == "__main__":
    if not TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN")

    if not os.getenv("FLASK_SECRET_KEY"):
        raise RuntimeError("Не задан FLASK_SECRET_KEY")

    init_db()

    web_thread = threading.Thread(
        target=run_web,
        daemon=True
    )

    web_thread.start()

    asyncio.run(run_bot())




