"""
Огородник 3.1 — Ферма Ваймиков
100 культур: магазин идёт от дешёвого к дорогому — чем дальше, тем дороже семена и тем больше урожай.
У каждого плода свой вес и шанс мутации: чем тяжелее плод и реже мутация, тем больше Ваймиков.

Запуск: pip install -r requirements.txt && BOT_TOKEN=твой_токен python main.py
"""

import asyncio
import glob
import html
import logging
import os
import random
import shutil
import sqlite3
import time

from aiogram import BaseMiddleware, Bot, Dispatcher, F
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (
    Message, CallbackQuery, BotCommand,
    BotCommandScopeDefault, BotCommandScopeAllPrivateChats,
    BotCommandScopeAllGroupChats, BotCommandScopeAllChatAdministrators,
    InlineKeyboardMarkup, InlineKeyboardButton
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode


# ---- мини-игры, вшитые в main.py: работают, даже если папка garden_game не загрузилась ----
_PESTS_SRC = r'''"""
Мини-игра «Вредители на грядке» 🐛

Поле 4×4: под клетками растут овощи, но прячутся 3 вредителя. Открывай клетки — каждая
следующая безопасная приносит больше Ваймиков. Можно забрать выигрыш в любой момент,
но если наткнёшься на вредителя — всё, что набрал в этой игре, пропадает.
После игры нужно подождать COOLDOWN секунд (чтобы не раздувать экономику).

Настройки — константы ниже. Файл ничего не импортирует из main.py: всё нужное
передаётся в setup() (так нет циклических импортов).
"""

import random
import time

from aiogram import F
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

SIZE = 4                  # поле SIZE × SIZE
PESTS = 3                 # вредителей на поле
COOLDOWN = 5 * 60         # пауза между играми, сек
SAFE = SIZE * SIZE - PESTS
VEGGIES = ["🥕", "🍅", "🥒", "🌽", "🥔", "🍆", "🥦", "🍓"]

TEXT = {
    "ru": {
        "title": "🐛 <b>Вредители на грядке</b>",
        "intro": ("Под клетками растут овощи, но прячутся вредители: {pests} из {total}.\n"
                  "Открывай клетки — каждая следующая даёт больше Ваймиков (первая +{first}, "
                  "все {safe} вместе — {top}).\n"
                  "Можно забрать выигрыш в любой момент, но вредитель съест всё, что набрал в этой игре.\n"
                  "Играть можно раз в {cd} мин."),
        "wait": "⏳ Следующая игра через {t}",
        "b_play": "🎮 Играть", "b_cash": "💰 Забрать {n}", "b_menu": "◀️ Меню",
        "board": "{title}\nОткрыто: {k}/{safe} · в кармане: {prize}\nСледующая клетка: +{nxt}",
        "lose": "{title}\n💥 Вредитель! Выигрыш ({lost}) пропал.",
        "cash": "{title}\n💰 Забрано: {prize}",
        "win": "{title}\n🏆 Все овощи собраны, вредителей обошёл! +{prize}",
        "opened": "Эта клетка уже открыта", "nogame": "Игра не найдена, начни заново",
        "need_first": "Сначала открой хотя бы одну клетку",
        "cd_alert": "Подожди: {t}",
        "m": "мин", "s": "с",
    },
    "en": {
        "title": "🐛 <b>Garden Pests</b>",
        "intro": ("Vegetables grow under the tiles, but {pests} of {total} hide pests.\n"
                  "Open tiles — each next one pays more (first +{first}, all {safe} together — {top}).\n"
                  "You can cash out any time, but a pest eats everything you won in this game.\n"
                  "You can play once every {cd} min."),
        "wait": "⏳ Next game in {t}",
        "b_play": "🎮 Play", "b_cash": "💰 Cash out {n}", "b_menu": "◀️ Menu",
        "board": "{title}\nOpened: {k}/{safe} · in your pocket: {prize}\nNext tile: +{nxt}",
        "lose": "{title}\n💥 A pest! Your winnings ({lost}) are gone.",
        "cash": "{title}\n💰 Cashed out: {prize}",
        "win": "{title}\n🏆 All vegetables collected, pests avoided! +{prize}",
        "opened": "This tile is already open", "nogame": "Game not found, start again",
        "need_first": "Open at least one tile first",
        "cd_alert": "Wait: {t}",
        "m": "m", "s": "s",
    },
    "uk": {
        "title": "🐛 <b>Шкідники на грядці</b>",
        "intro": ("Під клітинками ростуть овочі, але ховаються шкідники: {pests} із {total}.\n"
                  "Відкривай клітинки — кожна наступна дає більше Ваймиків (перша +{first}, "
                  "усі {safe} разом — {top}).\n"
                  "Можна забрати виграш у будь-який момент, але шкідник з'їсть усе, що набрав у цій грі.\n"
                  "Грати можна раз на {cd} хв."),
        "wait": "⏳ Наступна гра через {t}",
        "b_play": "🎮 Грати", "b_cash": "💰 Забрати {n}", "b_menu": "◀️ Меню",
        "board": "{title}\nВідкрито: {k}/{safe} · у кишені: {prize}\nНаступна клітинка: +{nxt}",
        "lose": "{title}\n💥 Шкідник! Виграш ({lost}) пропав.",
        "cash": "{title}\n💰 Забрано: {prize}",
        "win": "{title}\n🏆 Усі овочі зібрано, шкідників обійшов! +{prize}",
        "opened": "Ця клітинка вже відкрита", "nogame": "Гру не знайдено, почни знову",
        "need_first": "Спочатку відкрий хоча б одну клітинку",
        "cd_alert": "Зачекай: {t}",
        "m": "хв", "s": "с",
    },
}

GAMES = {}   # user_id -> {"pests": set, "opened": {idx: emoji}, "base": int}


def prize(k: int, base: int) -> int:
    """Выигрыш за k открытых безопасных клеток: растёт с каждой клеткой (треугольные числа)."""
    return base * k * (k + 1) // 2


def setup(dp, *, db, get_player, lang_of, own_cb, parse_own, safe_edit, money, deny):
    db.execute("CREATE TABLE IF NOT EXISTS garden_game (user_id INTEGER PRIMARY KEY, last_end REAL NOT NULL DEFAULT 0)")
    db.commit()

    def T(uid, key, **kw):
        s = TEXT.get(lang_of(uid), TEXT["ru"])[key]
        return s.format(**kw) if kw else s

    def base_of(uid) -> int:
        return max(1, get_player(uid)["plots_limit"] // 5)

    def cd_left(uid) -> float:
        row = db.execute("SELECT last_end FROM garden_game WHERE user_id = ?", (uid,)).fetchone()
        return max(0.0, (row["last_end"] if row else 0) + COOLDOWN - time.time())

    def fmt_wait(uid, sec) -> str:
        m, s = int(sec // 60), int(sec % 60)
        return f"{m} {T(uid, 'm')} {s} {T(uid, 's')}" if m else f"{s} {T(uid, 's')}"

    def finish(uid):
        db.execute("INSERT INTO garden_game (user_id, last_end) VALUES (?, ?) "
                   "ON CONFLICT(user_id) DO UPDATE SET last_end = excluded.last_end", (uid, time.time()))
        db.commit()
        GAMES.pop(uid, None)

    def pay(uid, amount):
        db.execute("UPDATE players SET vaimiki = vaimiki + ? WHERE user_id = ?", (amount, uid))
        db.commit()

    def menu_btn(uid):
        return InlineKeyboardButton(text=T(uid, "b_menu"), callback_data=own_cb("menu", uid))

    def intro_view(uid):
        base = base_of(uid)
        text = T(uid, "title") + "\n\n" + T(uid, "intro", pests=PESTS, total=SIZE * SIZE, safe=SAFE,
                                            first=prize(1, base), top=money(prize(SAFE, base)), cd=COOLDOWN // 60)
        b = InlineKeyboardBuilder()
        left = cd_left(uid)
        if left > 0:
            text += "\n\n" + T(uid, "wait", t=fmt_wait(uid, left))
        else:
            b.row(InlineKeyboardButton(text=T(uid, "b_play"), callback_data=own_cb("gg:new", uid)))
        b.row(menu_btn(uid))
        return text, b.as_markup()

    def board_view(uid, final=None):
        """final: None (идёт игра) | «lose» | «win» | «cash»."""
        g = GAMES.get(uid)
        k = len(g["opened"])
        base = g["base"]
        if final is None:
            text = T(uid, "board", title=T(uid, "title"), k=k, safe=SAFE, prize=money(prize(k, base)),
                     nxt=prize(k + 1, base) - prize(k, base))
        elif final == "lose":
            text = T(uid, "lose", title=T(uid, "title"), lost=money(prize(k, base)))
        elif final == "cash":
            text = T(uid, "cash", title=T(uid, "title"), prize=money(prize(k, base)))
        else:
            text = T(uid, "win", title=T(uid, "title"), prize=money(prize(k, base)))
        b = InlineKeyboardBuilder()
        for i in range(SIZE * SIZE):
            if i in g["opened"]:
                label, data = g["opened"][i], "gg:x"
            elif final is not None and i in g["pests"]:
                label, data = ("💥" if i == g.get("hit") else "🐛"), "gg:x"
            elif final is not None:
                label, data = "▫️", "gg:x"
            else:
                label, data = "🟫", f"gg:o:{i}"
            b.add(InlineKeyboardButton(text=label, callback_data=own_cb(data, uid)))
        b.adjust(SIZE)
        if final is None:
            if k:
                b.row(InlineKeyboardButton(text=T(uid, "b_cash", n=fmt_amount(prize(k, base))),
                                           callback_data=own_cb("gg:cash", uid)))
        else:
            b.row(menu_btn(uid))
        return text, b.as_markup()

    def fmt_amount(n) -> str:
        return f"{int(n):,}".replace(",", " ")

    def start_game(uid):
        GAMES[uid] = {"pests": set(random.sample(range(SIZE * SIZE), PESTS)), "opened": {}, "base": base_of(uid)}

    def current_view(uid):
        return board_view(uid) if uid in GAMES else intro_view(uid)

    # ---------- команда ----------
    @dp.message(Command("garden"))
    async def cmd_garden(message):
        text, kb = current_view(message.from_user.id)
        await message.answer(text, reply_markup=kb, parse_mode="HTML")

    # ---------- кнопки ----------
    @dp.callback_query(F.data.startswith("gg:"))
    async def cb_garden(c):
        payload, ok = parse_own(c)
        if not ok:
            return await deny(c)
        uid = c.from_user.id
        parts = payload.split(":")
        action = parts[1]

        if action == "x":
            return await c.answer()
        if action == "menu":
            await safe_edit(c, *current_view(uid))
            return await c.answer()
        if action == "new":
            left = cd_left(uid)
            if left > 0:
                return await c.answer(T(uid, "cd_alert", t=fmt_wait(uid, left)), show_alert=True)
            if uid not in GAMES:
                start_game(uid)
            await safe_edit(c, *board_view(uid))
            return await c.answer()

        g = GAMES.get(uid)
        if g is None:
            await c.answer(T(uid, "nogame"), show_alert=True)
            return await safe_edit(c, *intro_view(uid))

        if action == "cash":
            if not g["opened"]:
                return await c.answer(T(uid, "need_first"), show_alert=True)
            pay(uid, prize(len(g["opened"]), g["base"]))
            text, kb = board_view(uid, "cash")
            await safe_edit(c, text, kb)
            finish(uid)
            return await c.answer()

        if action == "o":
            i = int(parts[2])
            if i in g["opened"]:
                return await c.answer(T(uid, "opened"))
            if i in g["pests"]:
                g["hit"] = i
                text, kb = board_view(uid, "lose")
                await safe_edit(c, text, kb)
                finish(uid)
                return await c.answer()
            g["opened"][i] = random.choice(VEGGIES)
            if len(g["opened"]) >= SAFE:
                pay(uid, prize(SAFE, g["base"]))
                text, kb = board_view(uid, "win")
                await safe_edit(c, text, kb)
                finish(uid)
                return await c.answer()
            await safe_edit(c, *board_view(uid))
            return await c.answer()

        await c.answer()
'''

_CASINO_SRC = r'''"""
Казино «Слоты» 🎰 на Ваймики — настоящий стикер-автомат Телеграма.

Правила (настраиваются константами ниже):
  • две одинаковые картинки — выигрыш +25% от ставки (ставка возвращается);
  • три одинаковые — +200% от ставки (ставка возвращается);
  • иначе ставка сгорает.
Поздравление зависит от суммы выигрыша (TIERS в текстах).

Запуск: /casino, /slots (+ сумма) или слова «казино 100», «слоты 50», «казино все».
Файл ничего не импортирует из main.py — всё нужное приходит в setup().
"""

import asyncio
import html
import random

from aiogram import F
from aiogram.filters import Command, CommandObject
from aiogram.types import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

MIN_BET = 10
PCT_TWO = 25          # % от ставки за две одинаковые
PCT_THREE = 200       # % от ставки за три одинаковые
SPIN_WAIT = 2.8       # сколько ждём, пока доиграет анимация стикера, сек
PRESETS = (10, 50, 100, 500)

CASINO_WORDS = {"казино", "казик", "слоты", "слот", "крутить", "casino", "slots", "slot", "spin"}
ALL_WORDS = {"все", "всё", "всю", "all", "allin", "вабанк"}
SYMBOLS = ["BAR", "🍇", "🍋", "7️⃣"]   # так Телеграм кодирует барабаны: 0 BAR, 1 виноград, 2 лимон, 3 семёрка

TEXT = {
    "ru": {
        "title": "🎰 <b>Казино «Слоты»</b>",
        "intro": ("Крути автомат на Ваймики!\n\n"
                  "🍋🍋 Две одинаковые: <b>+{p2}%</b> от ставки\n"
                  "🎯 Три одинаковые: <b>+{p3}%</b> от ставки\n"
                  "🔥 Иначе ставка сгорает\n\n"
                  "Ставка: от {min}, максимума нет.\n"
                  "Пиши <code>/casino 100</code> или «казино 100» (можно «казино все»).\n"
                  "У тебя: {coins}"),
        "b_all": "Все", "b_menu": "◀️ Меню", "b_again": "🔁 Ещё раз",
        "bad_bet": "Минимальная ставка: {min} Ваймиков", "nomoney": "Не хватает Ваймиков. У тебя {have}",
        "busy": "Автомат ещё крутится…",
        "double": "Две одинаковые!", "triple": "🎉 ТРИ В РЯД!",
        "win": "{reels}\n\n{head}\n{cong}\n✅ <b>+{profit}</b>  (ставка {bet})\n💰 Баланс: {bal}",
        "lose": "{reels}\n\n{cong}\n🔥 −{bet}\n💰 Баланс: {bal}",
        "tiers": [(50, "Неплохо, так держать! 👍"), (500, "Отличный выигрыш! 🎉"),
                  (5000, "Вот это улов! 🥳🔥"), (50000, "Огромный выигрыш! 💰🤑"),
                  (float("inf"), "ДЖЕКПОТ ВЕКА! 👑💎🚀 Казино в шоке!")],
        "loses": ["Ваймики сгорели 🔥", "Не повезло, в следующий раз! 🍀", "Казино забрало ставку 😈",
                  "Мимо! Крути ещё 🎲"],
    },
    "en": {
        "title": "🎰 <b>Slots Casino</b>",
        "intro": ("Spin the slot machine for Vaimiks!\n\n"
                  "🍋🍋 Two the same: <b>+{p2}%</b> of your bet\n"
                  "🎯 Three the same: <b>+{p3}%</b> of your bet\n"
                  "🔥 Otherwise the bet is burned\n\n"
                  "Bet: from {min}, no maximum.\n"
                  "Type <code>/casino 100</code> or “casino 100” (or “casino all”).\n"
                  "You have: {coins}"),
        "b_all": "All", "b_menu": "◀️ Menu", "b_again": "🔁 Again",
        "bad_bet": "Minimum bet: {min} Vaimiks", "nomoney": "Not enough Vaimiks. You have {have}",
        "busy": "The machine is still spinning…",
        "double": "Two the same!", "triple": "🎉 THREE IN A ROW!",
        "win": "{reels}\n\n{head}\n{cong}\n✅ <b>+{profit}</b>  (bet {bet})\n💰 Balance: {bal}",
        "lose": "{reels}\n\n{cong}\n🔥 −{bet}\n💰 Balance: {bal}",
        "tiers": [(50, "Not bad, keep it up! 👍"), (500, "Great win! 🎉"),
                  (5000, "What a catch! 🥳🔥"), (50000, "Huge win! 💰🤑"),
                  (float("inf"), "JACKPOT OF THE CENTURY! 👑💎🚀 The casino is shocked!")],
        "loses": ["Your Vaimiks went up in flames 🔥", "Unlucky, next time! 🍀", "The casino took the bet 😈",
                  "Missed! Spin again 🎲"],
    },
    "uk": {
        "title": "🎰 <b>Казино «Слоти»</b>",
        "intro": ("Крути автомат на Ваймики!\n\n"
                  "🍋🍋 Дві однакові: <b>+{p2}%</b> від ставки\n"
                  "🎯 Три однакові: <b>+{p3}%</b> від ставки\n"
                  "🔥 Інакше ставка згорає\n\n"
                  "Ставка: від {min}, максимуму немає.\n"
                  "Пиши <code>/casino 100</code> або «казино 100» (можна «казино все»).\n"
                  "У тебе: {coins}"),
        "b_all": "Усе", "b_menu": "◀️ Меню", "b_again": "🔁 Ще раз",
        "bad_bet": "Мінімальна ставка: {min} Ваймиків", "nomoney": "Не вистачає Ваймиків. У тебе {have}",
        "busy": "Автомат ще крутиться…",
        "double": "Дві однакові!", "triple": "🎉 ТРИ В РЯД!",
        "win": "{reels}\n\n{head}\n{cong}\n✅ <b>+{profit}</b>  (ставка {bet})\n💰 Баланс: {bal}",
        "lose": "{reels}\n\n{cong}\n🔥 −{bet}\n💰 Баланс: {bal}",
        "tiers": [(50, "Непогано, так тримати! 👍"), (500, "Чудовий виграш! 🎉"),
                  (5000, "Оце улов! 🥳🔥"), (50000, "Величезний виграш! 💰🤑"),
                  (float("inf"), "ДЖЕКПОТ СТОЛІТТЯ! 👑💎🚀 Казино в шоці!")],
        "loses": ["Ваймики згоріли 🔥", "Не пощастило, наступного разу! 🍀", "Казино забрало ставку 😈",
                  "Повз! Крути ще 🎲"],
    },
}


def decode(value: int):
    """Значение стикера 🎰 (1..64) -> три барабана (0 BAR, 1 виноград, 2 лимон, 3 семёрка)."""
    v = value - 1
    return v % 4, (v // 4) % 4, (v // 16) % 4


def outcome(value: int, bet: int):
    """-> (сколько совпало: 0/2/3, чистый выигрыш; при проигрыше 0)."""
    a, b, c = decode(value)
    if a == b == c:
        return 3, bet * PCT_THREE // 100
    if a == b or b == c or a == c:
        return 2, max(1, bet * PCT_TWO // 100)
    return 0, 0


def _to_int(s: str) -> int:
    """Число из текста; слишком длинное -> огромное (всё равно больше баланса)."""
    return int(s) if len(s) <= 18 else 10 ** 18


def _norm(text) -> str:
    return (text or "").strip().lower().replace("ё", "е")


def parse_words(text):
    """«казино 100» / «слоты все» -> число или "all"; иначе None (обычная болтовня)."""
    words = [w.strip(".,!?:;") for w in _norm(text).split()]
    if len(words) != 2 or words[0] not in CASINO_WORDS:
        return None
    if words[1].isdigit():
        return _to_int(words[1])
    return "all" if words[1] in ALL_WORDS else None


def setup(dp, *, db, get_player, ensure_player, lang_of, own_cb, parse_own, safe_edit, money, deny):
    busy = set()

    def T(uid, key, **kw):
        s = TEXT.get(lang_of(uid), TEXT["ru"])[key]
        return s.format(**kw) if kw and isinstance(s, str) else s

    def esc(x):
        return html.escape(str(x))

    def intro_view(uid):
        text = T(uid, "title") + "\n\n" + T(uid, "intro", p2=PCT_TWO, p3=PCT_THREE, min=MIN_BET,
                                              coins=money(get_player(uid)["vaimiki"]))
        b = InlineKeyboardBuilder()
        for a in PRESETS:
            b.add(InlineKeyboardButton(text=str(a), callback_data=own_cb(f"cs:bet:{a}", uid)))
        b.add(InlineKeyboardButton(text=T(uid, "b_all"), callback_data=own_cb("cs:bet:all", uid)))
        b.adjust(5)
        b.row(InlineKeyboardButton(text=T(uid, "b_menu"), callback_data=own_cb("menu", uid)))
        return text, b.as_markup()

    def again_kb(uid, bet):
        b = InlineKeyboardBuilder()
        b.row(InlineKeyboardButton(text=f"{T(uid, 'b_again')} · {bet}", callback_data=own_cb(f"cs:bet:{bet}", uid)),
              InlineKeyboardButton(text=T(uid, "b_menu"), callback_data=own_cb("cs:menu", uid)))
        return b.as_markup()

    async def play(target, user, bet):
        """target — сообщение, рядом с которым играем (answer_dice/answer); bet — число или «all»."""
        uid = user.id
        group = getattr(target.chat, "type", "private") != "private"
        prefix = f"{esc(user.full_name)}:\n" if group else ""

        async def say(text, kb=None):
            await target.answer(prefix + text, reply_markup=kb, parse_mode="HTML")

        if uid in busy:
            return await say(T(uid, "busy"))
        balance = get_player(uid)["vaimiki"]
        if bet == "all":
            bet = balance
        if bet < MIN_BET:
            return await say(T(uid, "bad_bet", min=MIN_BET))
        if bet > balance:
            return await say(T(uid, "nomoney", have=money(balance)))

        busy.add(uid)
        try:
            # ставку списываем ДО броска — выйти из игры, не заплатив, нельзя
            cur = db.execute("UPDATE players SET vaimiki = vaimiki - ? WHERE user_id = ? AND vaimiki >= ?",
                             (bet, uid, bet))
            db.commit()
            if cur.rowcount != 1:
                return await say(T(uid, "nomoney", have=money(get_player(uid)["vaimiki"])))
            try:
                dice = await target.answer_dice(emoji="🎰")
            except Exception:
                db.execute("UPDATE players SET vaimiki = vaimiki + ? WHERE user_id = ?", (bet, uid))
                db.commit()
                raise
            value = dice.dice.value
            await asyncio.sleep(SPIN_WAIT)   # не спойлерим результат, пока крутится анимация

            matches, profit = outcome(value, bet)
            if matches:
                db.execute("UPDATE players SET vaimiki = vaimiki + ? WHERE user_id = ?", (bet + profit, uid))
                db.commit()
            reels = "  ".join(SYMBOLS[i] for i in decode(value))
            bal = money(get_player(uid)["vaimiki"])
            if matches:
                cong = next(t for limit, t in T(uid, "tiers") if profit < limit)
                head = T(uid, "triple" if matches == 3 else "double")
                text = T(uid, "win", reels=reels, head=head, cong=cong, profit=money(profit), bet=money(bet), bal=bal)
            else:
                text = T(uid, "lose", reels=reels, cong=random.choice(T(uid, "loses")), bet=money(bet), bal=bal)
            await say(text, again_kb(uid, bet))
        finally:
            busy.discard(uid)

    @dp.message(Command("casino", "slots"))
    async def cmd_casino(message, command: CommandObject):
        user = message.from_user
        ensure_player(user)
        arg = _norm(command.args or "").split()
        arg = arg[0] if arg else ""
        if arg.isdigit():
            return await play(message, user, _to_int(arg))
        if arg in ALL_WORDS:
            return await play(message, user, "all")
        text, kb = intro_view(user.id)
        await message.answer(text, reply_markup=kb, parse_mode="HTML")

    @dp.message(F.text.func(lambda t: parse_words(t) is not None))
    async def txt_casino(message):
        if message.from_user is None or message.from_user.is_bot:
            return
        ensure_player(message.from_user)
        await play(message, message.from_user, parse_words(message.text))

    @dp.callback_query(F.data.startswith("cs:"))
    async def cb_casino(c):
        payload, ok = parse_own(c)
        if not ok:
            return await deny(c)
        parts = payload.split(":")
        if parts[1] == "menu":
            await safe_edit(c, *intro_view(c.from_user.id))
            return await c.answer()
        if parts[1] == "bet":
            await c.answer()
            bet = "all" if parts[2] == "all" else int(parts[2])
            return await play(c.message, c.from_user, bet)
        await c.answer()
'''


try:                      # мини-игра лежит в папке garden_game/; без неё бот работает как раньше
    import garden_game
except Exception as _e:
    garden_game = None
    GARDEN_ERR = f"{type(_e).__name__}: {_e}"
    try:   # запасной вариант: файлы pests.py и casino.py лежат прямо рядом с main.py, без папки
        import types as _types
        import pests as _pests
        try:
            import casino as _casino
        except Exception:
            _casino = None
        garden_game = _types.SimpleNamespace(setup=_pests.setup, setup_casino=getattr(_casino, "setup", None))
        GARDEN_ERR = ""
        logging.info("Мини-игры подключены из файлов рядом с main.py")
    except Exception:
        try:   # последний вариант: берём игры, вшитые в этот же файл
            import types as _types2

            def _embed(name, src):
                m = _types2.ModuleType(name)
                exec(compile(src, f"<{name}>", "exec"), m.__dict__)
                return m

            garden_game = _types2.SimpleNamespace(setup=_embed("pests", _PESTS_SRC).setup,
                                                  setup_casino=_embed("casino", _CASINO_SRC).setup)
            GARDEN_ERR = ""
            logging.info("Мини-игры подключены из main.py")
        except Exception:
            logging.exception("Мини-игра не подключена: %s", _e)


def _load_token() -> str:
    """Токен берём из переменной окружения BOT_TOKEN или из файла token.txt (в код его не пишем!)."""
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token and os.path.exists("token.txt"):
        with open("token.txt", encoding="utf-8") as f:
            token = f.read().strip()
    return token


TOKEN = _load_token()
GARDEN_ON = False
CASINO_ON = False
GARDEN_ERR = globals().get("GARDEN_ERR", "")

CURRENCY = "Ваймики"
CURRENCY_EMOJI = "💎"
START_PLOTS = 5
MAX_PLOTS_LIMIT = 1000
START_VAIMIKI = 30


def plot_price(current_plots: int) -> int:
    """Цена следующей грядки (current_plots — сколько уже есть): от 66 до ~250 000 на последней."""
    return round(12 * current_plots * (1 + current_plots / 50))

# ==================== КУЛЬТУРЫ ====================
# Список идёт ПО ПОРЯДКУ магазина: от дешёвого к дорогому. Хочешь добавить культуру —
# вставь строку туда, где она должна стоять: цены, рост и урожай посчитаются сами.
# формат: (ключ, по-русски, English, українською, эмодзи, средний вес плода в кг)
CROP_LIST = [
    ("radish", "Редис", "Radish", "Редиска", "🌸", 0.05),
    ("lettuce", "Салат", "Lettuce", "Салат", "🥗", 0.25),
    ("carrot", "Морковь", "Carrot", "Морква", "🥕", 0.15),
    ("spinach", "Шпинат", "Spinach", "Шпинат", "🍃", 0.05),
    ("dill", "Укроп", "Dill", "Кріп", "🌿", 0.03),
    ("parsley", "Петрушка", "Parsley", "Петрушка", "☘️", 0.03),
    ("onion", "Лук", "Onion", "Цибуля", "🧅", 0.15),
    ("cucumber", "Огурец", "Cucumber", "Огірок", "🥒", 0.2),
    ("peas", "Горох", "Peas", "Горох", "🌱", 0.02),
    ("beet", "Свёкла", "Beetroot", "Буряк", "🥣", 0.3),
    ("potato", "Картошка", "Potato", "Картопля", "🥔", 0.2),
    ("cabbage", "Капуста", "Cabbage", "Капуста", "🥬", 1.5),
    ("zucchini", "Кабачок", "Zucchini", "Кабачок", "🎍", 0.5),
    ("tomato", "Помидор", "Tomato", "Помідор", "🍅", 0.2),
    ("garlic", "Чеснок", "Garlic", "Часник", "🧄", 0.05),
    ("beans", "Фасоль", "Beans", "Квасоля", "🫘", 0.02),
    ("strawberry", "Клубника", "Strawberry", "Полуниця", "🍓", 0.02),
    ("apple", "Яблоко", "Apple", "Яблуко", "🍎", 0.2),
    ("pear", "Груша", "Pear", "Груша", "🍐", 0.2),
    ("peanut", "Арахис", "Peanut", "Арахіс", "🥜", 0.03),
    ("corn", "Кукуруза", "Corn", "Кукурудза", "🌽", 0.3),
    ("pepper", "Перец", "Bell pepper", "Перець", "🫑", 0.2),
    ("cauliflower", "Цветная капуста", "Cauliflower", "Цвітна капуста", "☁️", 0.9),
    ("broccoli", "Брокколи", "Broccoli", "Броколі", "🥦", 0.4),
    ("raspberry", "Малина", "Raspberry", "Малина", "❤️🍓", 0.015),
    ("cherry", "Вишня", "Cherry", "Вишня", "🍒", 0.008),
    ("plum", "Слива", "Plum", "Слива", "💜🍑", 0.06),
    ("lemon", "Лимон", "Lemon", "Лимон", "🍋", 0.12),
    ("blueberry", "Черника", "Blueberry", "Чорниця", "🫐", 0.01),
    ("walnut", "Грецкий орех", "Walnut", "Волоський горіх", "🌰", 0.03),
    ("eggplant", "Баклажан", "Eggplant", "Баклажан", "🍆", 0.3),
    ("pumpkin", "Тыква", "Pumpkin", "Гарбуз", "🎃", 8.0),
    ("grape", "Виноград", "Grapes", "Виноград", "🍇", 0.4),
    ("peach", "Персик", "Peach", "Персик", "🍑", 0.15),
    ("banana", "Банан", "Banana", "Банан", "🍌", 0.15),
    ("orange", "Апельсин", "Orange", "Апельсин", "🍊", 0.2),
    ("hazelnut", "Фундук", "Hazelnut", "Фундук", "🌰🍫", 0.02),
    ("oyster_mushroom", "Вёшенка", "Oyster mushroom", "Глива", "🤍🍄", 0.05),
    ("asparagus", "Спаржа", "Asparagus", "Спаржа", "🎋", 0.03),
    ("watermelon", "Арбуз", "Watermelon", "Кавун", "🍉", 6.0),
    ("melon", "Дыня", "Melon", "Диня", "🍈", 1.8),
    ("kiwi", "Киви", "Kiwi", "Ківі", "🥝", 0.08),
    ("chestnut", "Каштан", "Chestnut", "Каштан", "🌰🔥", 0.02),
    ("sweet_potato", "Батат", "Sweet potato", "Батат", "🍠", 0.3),
    ("ginger", "Имбирь", "Ginger", "Імбир", "🤎🌿", 0.1),
    ("artichoke", "Артишок", "Artichoke", "Артишок", "🌷", 0.3),
    ("almond", "Миндаль", "Almond", "Мигдаль", "🌰🌸", 0.02),
    ("shiitake", "Шиитаке", "Shiitake", "Шиітаке", "🍄", 0.05),
    ("avocado", "Авокадо", "Avocado", "Авокадо", "🥑", 0.2),
    ("mango", "Манго", "Mango", "Манго", "🥭", 0.35),
    ("pineapple", "Ананас", "Pineapple", "Ананас", "🍍", 1.6),
    ("coconut", "Кокос", "Coconut", "Кокос", "🥥", 0.9),
    ("pomegranate", "Гранат", "Pomegranate", "Гранат", "❤️✨", 0.3),
    ("fig", "Инжир", "Fig", "Інжир", "🤎🍐", 0.06),
    ("chili", "Чили", "Chili", "Чилі", "🌶️", 0.02),
    ("pecan", "Пекан", "Pecan", "Пекан", "🌰🥧", 0.02),
    ("chanterelle", "Лисичка", "Chanterelle", "Лисичка", "🧡🍄", 0.04),
    ("cranberry", "Клюква", "Cranberry", "Журавлина", "❤️🫐", 0.01),
    ("papaya", "Папайя", "Papaya", "Папайя", "🧡🍈", 0.8),
    ("pomelo", "Помело", "Pomelo", "Помело", "💛🍊", 0.8),
    ("dragonfruit", "Питахайя", "Dragon fruit", "Пітахая", "🐉", 0.4),
    ("lychee", "Личи", "Lychee", "Лічі", "🌹🥥", 0.02),
    ("passionfruit", "Маракуйя", "Passion fruit", "Маракуя", "🌺💜", 0.05),
    ("persimmon", "Хурма", "Persimmon", "Хурма", "🧡🍅", 0.2),
    ("macadamia", "Макадамия", "Macadamia", "Макадамія", "🤎🥜", 0.01),
    ("pine_nut", "Кедровый орех", "Pine nut", "Кедровий горіх", "🌲🌰", 0.01),
    ("porcini", "Белый гриб", "Porcini", "Білий гриб", "🤎🍄", 0.2),
    ("cardamom", "Кардамон", "Cardamom", "Кардамон", "🌿✨", 0.01),
    ("cinnamon", "Корица", "Cinnamon", "Кориця", "🍂", 0.02),
    ("jackfruit", "Джекфрут", "Jackfruit", "Джекфрут", "🌳🍈", 9.0),
    ("goji", "Годжи", "Goji berry", "Годжі", "🧡🌿", 0.01),
    ("acai", "Асаи", "Acai", "Асаї", "💜🫐", 0.01),
    ("durian", "Дуриан", "Durian", "Дуріан", "🦔", 2.5),
    ("mangosteen", "Мангостан", "Mangosteen", "Мангостан", "💜👸", 0.1),
    ("rambutan", "Рамбутан", "Rambutan", "Рамбутан", "❤️🦔", 0.03),
    ("brazil_nut", "Бразильский орех", "Brazil nut", "Бразильський горіх", "🌳🌰", 0.02),
    ("morel", "Сморчок", "Morel", "Зморшок", "🧠🍄", 0.03),
    ("wasabi", "Васаби", "Wasabi", "Васабі", "🍣💚", 0.1),
    ("pistachio_fruit", "Фисташка", "Pistachio", "Фісташка", "💚🥜", 0.01),
    ("cashew_fruit", "Кешью", "Cashew", "Кеш'ю", "🥜🍎", 0.01),
    ("starfruit", "Карамбола", "Starfruit", "Карамбола", "⭐", 0.1),
    ("soursop", "Сметанное яблоко", "Soursop", "Сметанне яблуко", "💚🍈", 1.2),
    ("vanilla", "Ваниль", "Vanilla", "Ваніль", "🍦🌼", 0.01),
    ("olive", "Олива", "Olive", "Оливка", "🫒", 0.005),
    ("saffron", "Шафран", "Saffron", "Шафран", "🌺🧡", 0.002),
    ("truffle", "Трюфель", "Truffle", "Трюфель", "🖤🍄", 0.1),
    ("matsutake", "Мацутаке", "Matsutake", "Мацутаке", "🌲🍄", 0.08),
    ("black_walnut", "Чёрный орех", "Black walnut", "Чорний горіх", "🖤🌰", 0.04),
    ("pili_nut", "Пили", "Pili nut", "Пілі", "🤎✨", 0.02),
    ("baobab", "Баобаб", "Baobab", "Баобаб", "🌳", 1.0),
    ("miracle_fruit", "Чудо-ягода", "Miracle berry", "Диво-ягода", "🔮🍒", 0.01),
    ("jabuticaba", "Жабутикаба", "Jabuticaba", "Жабутикаба", "🌳🍇", 0.03),
    ("cupuacu", "Купуасу", "Cupuaçu", "Купуасу", "🍫🥥", 1.0),
    ("durian_monthong", "Дуриан Монтонг", "Monthong durian", "Дуріан Монтонг", "🦔👑", 3.0),
    ("dragonfruit_yellow", "Жёлтая питахайя", "Yellow dragon fruit", "Жовта пітахая", "🐉🌟", 0.4),
    ("golden_apple", "Золотое яблоко", "Golden apple", "Золоте яблуко", "🌟🍎", 0.3),
    ("carolina_reaper", "Каролинский жнец", "Carolina Reaper", "Каролінський жнець", "💀🌶️", 0.01),
    ("jackfruit_honey", "Джекфрут медовый", "Honey jackfruit", "Джекфрут медовий", "🍯🍈", 9.0),
    ("mangosteen_premium", "Мангостан премиум", "Premium mangosteen", "Мангостан преміум", "💜👑", 0.1),
    ("golden_walnut", "Золотой орех", "Golden walnut", "Золотий горіх", "👑🌰", 0.05),
    # ---- дорогие сорта ----
    ("white_strawberry", "Белая клубника «Бидзин»", "White strawberry “Bijin”", "Біла полуниця «Біджін»", "🤍🍓", 0.05),
    ("blue_java_banana", "Банан «Блю Джава»", "“Blue Java” banana", "Банан «Блю Джава»", "🍌🍦", 0.2),
    ("finger_lime", "Лайм-икра", "Finger lime", "Лайм-ікра", "🍋✨", 0.03),
    ("pink_pineapple", "Розовый ананас", "Pink pineapple", "Рожевий ананас", "🍍🌸", 1.5),
    ("shine_muscat", "Шайн-мускат", "Shine Muscat", "Шайн-мускат", "🍇✨", 0.6),
    ("moon_drops", "Лунные капли", "Moon Drops grapes", "Місячні краплі", "🌙🍇", 0.4),
    ("rainbow_corn", "Радужная кукуруза", "Rainbow corn", "Райдужна кукурудза", "🌈🌽", 0.3),
    ("dekopon", "Декопон", "Dekopon", "Декопон", "🍊🔝", 0.3),
    ("buddha_hand", "Рука Будды", "Buddha's hand", "Рука Будди", "🖐️🍋", 0.5),
    ("square_watermelon", "Квадратный арбуз", "Square watermelon", "Квадратний кавун", "🧊🍉", 5.0),
    ("densuke", "Дэнсукэ (чёрный арбуз)", "Densuke (black watermelon)", "Денсуке (чорний кавун)", "🖤🍉", 8.0),
    ("ruby_roman", "Рубиновый Роман", "Ruby Roman grapes", "Рубіновий Роман", "🍇🏆", 0.5),
    ("miyazaki_mango", "Яйцо солнца (манго)", "Sun egg mango", "Яйце сонця (манго)", "☀️🥭", 0.4),
    ("yubari_king", "Юбари Кинг", "Yubari King melon", "Юбарі Кінг", "👑🍈", 1.4),
    ("heligan_pineapple", "Ананас «Хелиган»", "Heligan pineapple", "Ананас «Хеліган»", "🏰🍍", 1.6),
    ("kopi_luwak", "Кофе Копи Лювак", "Kopi Luwak coffee", "Кава Копі Лювак", "☕🐾", 0.01),
    ("white_truffle", "Белый трюфель из Альбы", "Alba white truffle", "Білий трюфель з Альби", "🤍🍄✨", 0.08),
    ("immortality_peach", "Персик бессмертия", "Peach of immortality", "Персик безсмертя", "🍑🌙", 0.3),
    ("dragon_egg", "Драконье яйцо", "Dragon egg", "Драконяче яйце", "🥚🐉", 2.0),
    ("cosmic_melon", "Космическая дыня", "Cosmic melon", "Космічна диня", "🌌🍈", 3.0),
]

# --- как считается прогрессия (крути под себя) ---
PRICE_GROWTH = 0.05      # цена плода каждый раз растёт минимум на 1 и на ~5%
SEED_PRICE_MULT = 2      # семя стоит в 2 раза дороже среднего плода
TIER_SPAN = 99           # рост и урожай «растут» по этой шкале; новые сорта продолжают тренд
GROW_MIN_FIRST = 15      # рост первой культуры, минут
GROW_MIN_PER_TIER = 165  # +столько минут к росту на каждые TIER_SPAN культур
YIELD_AVG_FIRST = 8      # плодов с грядки в среднем у первой культуры
YIELD_AVG_PER_TIER = 6   # +столько плодов на каждые TIER_SPAN культур


def _build_crops() -> dict:
    """ключ -> (название по-русски, эмодзи, цена плода, рост в секундах, урожай от, урожай до)"""
    crops = {}
    value = 0
    for i, (key, ru, _en, _uk, emoji, _kg) in enumerate(CROP_LIST):
        value = 1 if i == 0 else value + max(1, round(value * PRICE_GROWTH))  # строго растёт
        t = i / TIER_SPAN
        grow_min = 5 * round((GROW_MIN_FIRST + GROW_MIN_PER_TIER * t) / 5)
        avg_yield = YIELD_AVG_FIRST + YIELD_AVG_PER_TIER * t
        crops[key] = (ru, emoji, value, grow_min * 60, round(avg_yield * 0.7), round(avg_yield * 1.3))
    return crops


CROPS = _build_crops()
CROP_ORDER = [row[0] for row in CROP_LIST]
CROP_NAMES = {row[0]: {"ru": row[1], "en": row[2], "uk": row[3]} for row in CROP_LIST}
BASE_WEIGHT = {row[0]: row[5] for row in CROP_LIST}

START_SEEDS = {"radish": 3, "lettuce": 2}

# ==================== ВЕС ====================
WEIGHT_POWER = 1.5      # цена растёт как (вес / средний вес) ** WEIGHT_POWER
GIANT_CHANCE = 0.03     # шанс гиганта (вес в 1.8–3 раза больше среднего)


def seed_price(key: str) -> int:
    return CROPS[key][2] * SEED_PRICE_MULT


def fmt_num(n) -> str:
    return f"{int(n):,}".replace(",", " ")


def money(n) -> str:
    return f"{fmt_num(n)} {CURRENCY_EMOJI}"


# ==================== МУТАЦИИ ====================
# ключ: (название по-русски, эмодзи, множитель цены, шанс в % на каждый плод)
# чем реже мутация — тем больше множитель
MUTATIONS = {
    "wet":     ("Мокрый",      "💧", 2,   12.0),
    "chilled": ("Холодный",    "❄️", 3,   6.0),
    "moonlit": ("Лунный",      "🌙", 5,   3.0),
    "golden":  ("Золотой",     "✨", 10,  1.2),
    "frozen":  ("Ледяной",     "🧊", 20,  0.5),
    "rainbow": ("Радужный",    "🌈", 50,  0.15),
    "thunder": ("Громовой",    "⚡", 100, 0.04),
}
MUT_NAMES = {
    "wet": {"ru": "Мокрый", "en": "Wet", "uk": "Мокрий"},
    "chilled": {"ru": "Холодный", "en": "Chilled", "uk": "Холодний"},
    "moonlit": {"ru": "Лунный", "en": "Moonlit", "uk": "Місячний"},
    "golden": {"ru": "Золотой", "en": "Golden", "uk": "Золотий"},
    "frozen": {"ru": "Ледяной", "en": "Frozen", "uk": "Крижаний"},
    "rainbow": {"ru": "Радужный", "en": "Rainbow", "uk": "Райдужний"},
    "thunder": {"ru": "Громовой", "en": "Thunder", "uk": "Громовий"},
}


def roll_mutation():
    """Вернёт ключ мутации или None. У плода максимум одна мутация."""
    r = random.random() * 100
    acc = 0.0
    for key, (_, _, _, chance) in MUTATIONS.items():
        acc += chance
        if r < acc:
            return key
    return None


def roll_fruit(crop_key: str):
    """Один плод: (вес в кг, мутация или None, цена в Ваймиках — дробная)."""
    if random.random() < GIANT_CHANCE:
        ratio = random.uniform(1.8, 3.0)
    else:
        ratio = random.uniform(0.6, 1.4)
    mut = roll_mutation()
    mult = MUTATIONS[mut][2] if mut else 1
    value = CROPS[crop_key][2] * (ratio ** WEIGHT_POWER) * mult
    return BASE_WEIGHT[crop_key] * ratio, mut, value


def roll_harvest(crop_keys):
    """Собирает урожай со списка грядок (по одному ключу культуры на грядку)."""
    per_crop = {}   # культура -> {"amt", "value" (дробная), "best_w"}
    muts = {}       # мутация -> сколько штук
    best = []       # топ-3 самых дорогих плода: (цена, культура, вес, мутация)
    for crop in crop_keys:
        ymin, ymax = CROPS[crop][4], CROPS[crop][5]
        d = per_crop.setdefault(crop, {"amt": 0, "value": 0.0, "best_w": 0.0})
        for _ in range(random.randint(ymin, ymax)):
            w, mut, val = roll_fruit(crop)
            d["amt"] += 1
            d["value"] += val
            if w > d["best_w"]:
                d["best_w"] = w
            if mut:
                muts[mut] = muts.get(mut, 0) + 1
            if len(best) < 3 or val > best[-1][0]:
                best.append((val, crop, w, mut))
                best.sort(key=lambda t: -t[0])
                del best[3:]
    total = 0
    for d in per_crop.values():
        d["coins"] = max(1, round(d["value"]))
        total += d["coins"]
    return {"crops": per_crop, "muts": muts, "best": best, "total": total}


# ==================== ПЕРЕВОДЫ ====================
# Чтобы добавить язык: допиши его в LANGS и скопируй блок "en" под своим кодом (все ключи обязательны).
LANGS = {"ru": "🇷🇺 Русский", "en": "🇬🇧 English", "uk": "🇺🇦 Українська"}

STR = {
    "ru": {
        "cur": "Ваймики", "u_g": "г", "u_kg": "кг",
        "dur_min": "{m} мин", "dur_hm": "{h}ч {m}м", "dur_h": "{h}ч",
        "t_ready": "✅ Готово!", "t_ms": "{m}м {s}с", "t_hm": "{h}ч {m}м",
        # кнопки
        "b_farm": "🌾 Ферма", "b_harvest": "🧺 Собрать ({n})", "b_harvest0": "🧺 Собрать",
        "b_shop": "🛒 Магазин", "b_plant": "🌱 Посадить", "b_profile": "👤 Профиль", "b_tops": "🏆 Топы",
        "b_help": "ℹ️ Помощь", "b_menu": "◀️ Меню", "b_back": "◀️ Назад", "b_back_farm": "◀️ Ферма",
        "b_plots": "📐 Грядки", "b_refresh": "🔄 Обновить", "b_to_shop": "🛒 В магазин",
        "b_to_list": "◀️ К списку", "b_to_tops": "◀️ К топам", "b_home": "🏠 Меню",
        "b_all": "Все ({n})", "b_max": "Макс ({n})", "b_plots_max": "Макс +{a}",
        "b_plant_this": "🌱 Посадить (семян: {n})",
        "b_notify_on": "🔔 Уведомления: вкл", "b_notify_off": "🔕 Уведомления: выкл", "b_lang": "🌐 Язык",
        "b_top_money": "💎 Топ Ваймиков", "b_top_heavy": "⚖️ Тяжелейшие",
        "b_scope_chat": "💬 Чат", "b_scope_all": "🌍 Общий",
        # общие сообщения
        "not_yours": "⛔ Это кнопки другого игрока. Открой /start у себя.",
        "no_crop": "Нет такой культуры", "err_generic": "⚠️ Что-то пошло не так, попробуй ещё раз",
        # меню и старт
        "menu_head": "🏠 <b>Главное меню</b>", "menu_plots": "🌾 Грядок: {n}/{limit}", "menu_ready": "🧺 готово: <b>{n}</b>",
        "start_intro": "🌾 <b>Ферма Ваймиков</b>\nСажай, собирай, зарабатывай 💎. Плоды бывают тяжёлыми и мутировавшими ✨\n\n",
        # ферма
        "farm_title": "🌾 <b>Твоя ферма</b>  ({n}/{limit} грядок)\n",
        "farm_empty": "Грядки пустые. Нажми «Посадить».",
        "st_ready": "✅ готово", "st_mixed": "✅ {rd} · ⏳ {t}", "st_wait": "⏳ {t}",
        "farm_more": "…и ещё {n} культур",
        "farm_ready_total": "\n🎉 Готово к сбору: <b>{n}</b>",
        "farm_free": "\nСвободных грядок: <b>{n}</b>", "farm_next": "След. грядка: {price}",
        # посадка
        "plant_title": "🌱 <b>Посадка</b>\nСвободных грядок: <b>{free}</b>",
        "plant_noseeds": "\n\nСемян нет — купи их в магазине.",
        "plant_crop": "{em} <b>{name}</b>\n{dur} · {ymin}–{ymax} шт · семян {seeds} · грядок {free}\n\nСколько посадить?",
        "plant_none": "Нет семян или свободных грядок!", "plant_bad": "Нельзя посадить",
        "plant_bad_n": "Нельзя посадить столько", "plant_alert": "Посажено {n} × {em} {name}!",
        # магазин
        "shop_head": "🛒 <b>Магазин</b> · {coins}\n{a}–{b} из {n} · чем дальше, тем выгоднее · 🔒 не хватает",
        "seed_title": "{em} <b>{name}</b> — №{i} из {n}",
        "seed_l1": "Семя <b>{price}</b> · у тебя {coins}",
        "seed_l2": "{dur} · {ymin}–{ymax} шт · плод ≈ {val} · ~{w}",
        "seed_l3": "С грядки ≈ {pay} + бонусы веса и мутаций",
        "seed_short": "\nНе хватает {x}", "seed_ask": "\nСколько купить?",
        "buy_note": "✅ Куплено: {n} шт за {cost}", "buy_alert": "+{n} {em} {name} за {cost}!",
        "buy_nomoney": "Недостаточно Ваймиков!", "buy_bad": "Нельзя купить",
        # грядки
        "plots_head": "📐 <b>Грядки</b>: {n}/{max} · {coins}", "plots_next": "Следующая: {price}",
        "plots_short": "Не хватает {x}", "plots_can": "Можно купить: {n}",
        "plots_max": "Это максимум грядок 🎉", "plots_note": "✅ Куплено {k} за {cost}",
        "plots_alert": "+{k} грядок!", "plots_bad": "Нельзя купить столько грядок",
        "plots_need": "Нужно {need}, у тебя {have}",
        # сбор
        "harv_title": "🧺 <b>Урожай собран!</b>\n", "harv_more": "…и ещё {n} культур",
        "harv_muts": "\n🧬 Мутации: {s}", "harv_best": "\n🏅 <b>Лучшие плоды:</b>",
        "harv_total": "\n💰 +{n} {cur}", "harv_none": "Ещё нечего собирать 🌱", "harv_done": "Готово!",
        "nothing_empty": "На грядках пусто 🌱 Напиши «посадить» (если есть семена) или загляни в /shop.",
        "nothing_wait": "Пока ничего не созрело 🌱 Ближайший урожай: {t}",
        # посадка словами
        "pr_nofree": "Все грядки заняты. Напиши «сбор» или купи ещё грядок: /farm → 📐 Грядки",
        "pr_noseeds_crop": "Нет семян: {em} {name}. Купи в магазине: /shop",
        "pr_noseeds": "Семян нет. Купи в магазине: /shop",
        "pr_planted": "🌱 <b>Посажено:</b> {s}\nВсего: {total} · свободных грядок: {free}",
        "pr_more": "…и ещё {n}", "pr_left": "\nСемян осталось: {n}", "pr_first": "\nПервые созреют через {t}",
        # профиль
        "prof_plots": "Грядок: <b>{n}</b>/{max}", "prof_notify_on": "🔔 Уведомления: вкл",
        "prof_notify_off": "🔕 Уведомления: выкл", "prof_lang": "🌐 Язык: {name}",
        "prof_heavy": "⚖️ Рекорд веса: {em} {name} — {w}", "prof_muts": "🧬 Мутации: {s}",
        "prof_collected": "📦 Собрано (топ):", "prof_row": "{em} {name}: семян {seeds} | собрано {h}",
        "prof_empty": "Пока пусто",
        # топы
        "tops_title": "🏆 <b>Топы</b>",
        "scope_chat": "💬 Топ чата «{title}»", "scope_all": "🌍 Общий топ",
        "top_v_title": "💎 <b>Топ по {cur}</b>", "top_h_title": "⚖️ <b>Самые тяжёлые плоды</b>",
        "top_c_title": "{em} <b>Топ по {name}</b>", "top_empty": "Пока пусто",
        "top_chat_empty": "Пока пусто. Нажми любую кнопку бота или напиши «сбор» в этом чате — и ты в топе чата.",
        "top_n": "{n} шт", "top_none": "Нет",
        # справка, статистика, уведомления, язык
        "help": ("ℹ️ <b>Как играть</b>\n\nКупи семена 🛒 → посади 🌱 → собери 🧺 → получи {cur}.\n"
                 "⌨️ Можно просто писать в чат: «сбор» и «посадить» (или «посадить морковь 5»).\n"
                 "💸 Перевод: ответь на сообщение игрока и напиши «дать 100» или /pay @ник 100.\n"
                 "🐛 Мини-игра на грядке: /garden\n"
                 "🎰 Казино на Ваймики: /casino 100 или «казино 100»\n"
                 "🔔 Бот сам напишет, когда урожай созрел (выключить: /notify).\n"
                 "🏆 В группах есть два топа: чата и общий.\n"
                 "Магазин идёт от дешёвого к дорогому: дальше — дороже семена и дольше рост, зато урожай выгоднее.\n\n"
                 "⚖️ Чем тяжелее плод, тем он дороже (бывают гиганты до ×3).\n\n"
                 "🧬 <b>Мутации</b> (×к цене · шанс):\n{muts}\n\n"
                 "Грядок: {start} в начале, максимум {max} · культур: {n}"),
        "stats": "📊 Игроков в базе: <b>{p}</b>\n🌱 Грядок посажено: {g}\n💾 Файл базы: {kb} КБ",
        "notify_on_msg": "🔔 Уведомления о созревшем урожае включены", "notify_off_msg": "🔕 Уведомления выключены",
        "notify_on_alert": "🔔 Включено", "notify_off_alert": "🔕 Выключено",
        "ready_text": "🌱 {who}урожай созрел!\n{items}\nГотово грядок: <b>{n}</b>\nНапиши «сбор» или нажми кнопку.",
        "ready_more": "…и ещё {n}",
        "lang_pick": "🌐 Выбери язык / Choose language / Обери мову", "lang_set": "✅ Язык: {name}",
        # команды и описание бота
        "cmd_start": "🌱 Старт / меню", "cmd_farm": "🌾 Ферма", "cmd_shop": "🛒 Магазин", "cmd_balance": "👤 Профиль",
        "cmd_top": "🏆 Топы", "cmd_help": "ℹ️ Помощь", "cmd_notify": "🔔 Уведомления вкл/выкл", "cmd_lang": "🌐 Язык",
        "bot_desc": ("🌱 Огородник — ферма прямо в Телеграме!\n\nПокупай семена, сажай, жди урожай и зарабатывай 💎 Ваймики. "
                     "{n} культур: от редиса до космической дыни. У каждого плода свой вес, а ещё бывают мутации с множителем до ×100 ⚡\n\n"
                     "Пиши «сбор» и «посадить» прямо в чат — бот сам напишет, когда урожай созрел. До 1000 грядок, топ чата и общий топ.\n\n"
                     "Жми «Запустить» 👇"),
        "bot_short": "🌱 Ферма в Телеграме: сажай, собирай, лови мутации ×100 и лезь в топ. Пиши «сбор»!",
    },
    "en": {
        "cur": "Vaimiks", "u_g": "g", "u_kg": "kg",
        "dur_min": "{m} min", "dur_hm": "{h}h {m}m", "dur_h": "{h}h",
        "t_ready": "✅ Ready!", "t_ms": "{m}m {s}s", "t_hm": "{h}h {m}m",
        "b_farm": "🌾 Farm", "b_harvest": "🧺 Harvest ({n})", "b_harvest0": "🧺 Harvest",
        "b_shop": "🛒 Shop", "b_plant": "🌱 Plant", "b_profile": "👤 Profile", "b_tops": "🏆 Leaderboards",
        "b_help": "ℹ️ Help", "b_menu": "◀️ Menu", "b_back": "◀️ Back", "b_back_farm": "◀️ Farm",
        "b_plots": "📐 Plots", "b_refresh": "🔄 Refresh", "b_to_shop": "🛒 To the shop",
        "b_to_list": "◀️ To the list", "b_to_tops": "◀️ To leaderboards", "b_home": "🏠 Menu",
        "b_all": "All ({n})", "b_max": "Max ({n})", "b_plots_max": "Max +{a}",
        "b_plant_this": "🌱 Plant (seeds: {n})",
        "b_notify_on": "🔔 Notifications: on", "b_notify_off": "🔕 Notifications: off", "b_lang": "🌐 Language",
        "b_top_money": "💎 Top Vaimiks", "b_top_heavy": "⚖️ Heaviest",
        "b_scope_chat": "💬 Chat", "b_scope_all": "🌍 Global",
        "not_yours": "⛔ These buttons belong to another player. Open /start for yourself.",
        "no_crop": "No such crop", "err_generic": "⚠️ Something went wrong, please try again",
        "menu_head": "🏠 <b>Main menu</b>", "menu_plots": "🌾 Plots: {n}/{limit}", "menu_ready": "🧺 ready: <b>{n}</b>",
        "start_intro": "🌾 <b>Vaimik Farm</b>\nPlant, harvest, earn 💎. Fruits can be heavy and mutated ✨\n\n",
        "farm_title": "🌾 <b>Your farm</b>  ({n}/{limit} plots)\n",
        "farm_empty": "Your plots are empty. Tap “Plant”.",
        "st_ready": "✅ ready", "st_mixed": "✅ {rd} · ⏳ {t}", "st_wait": "⏳ {t}",
        "farm_more": "…and {n} more crops",
        "farm_ready_total": "\n🎉 Ready to harvest: <b>{n}</b>",
        "farm_free": "\nFree plots: <b>{n}</b>", "farm_next": "Next plot: {price}",
        "plant_title": "🌱 <b>Planting</b>\nFree plots: <b>{free}</b>",
        "plant_noseeds": "\n\nNo seeds — buy some in the shop.",
        "plant_crop": "{em} <b>{name}</b>\n{dur} · {ymin}–{ymax} pcs · seeds {seeds} · free plots {free}\n\nHow many to plant?",
        "plant_none": "No seeds or free plots!", "plant_bad": "Can't plant that",
        "plant_bad_n": "Can't plant that many", "plant_alert": "Planted {n} × {em} {name}!",
        "shop_head": "🛒 <b>Shop</b> · {coins}\n{a}–{b} of {n} · the further, the better · 🔒 not enough",
        "seed_title": "{em} <b>{name}</b> — #{i} of {n}",
        "seed_l1": "Seed <b>{price}</b> · you have {coins}",
        "seed_l2": "{dur} · {ymin}–{ymax} pcs · fruit ≈ {val} · ~{w}",
        "seed_l3": "Per plot ≈ {pay} + weight and mutation bonuses",
        "seed_short": "\nYou need {x} more", "seed_ask": "\nHow many to buy?",
        "buy_note": "✅ Bought: {n} pcs for {cost}", "buy_alert": "+{n} {em} {name} for {cost}!",
        "buy_nomoney": "Not enough Vaimiks!", "buy_bad": "Can't buy that",
        "plots_head": "📐 <b>Plots</b>: {n}/{max} · {coins}", "plots_next": "Next: {price}",
        "plots_short": "You need {x} more", "plots_can": "You can buy: {n}",
        "plots_max": "That's the maximum number of plots 🎉", "plots_note": "✅ Bought {k} for {cost}",
        "plots_alert": "+{k} plots!", "plots_bad": "Can't buy that many plots",
        "plots_need": "You need {need}, you have {have}",
        "harv_title": "🧺 <b>Harvest collected!</b>\n", "harv_more": "…and {n} more crops",
        "harv_muts": "\n🧬 Mutations: {s}", "harv_best": "\n🏅 <b>Best fruits:</b>",
        "harv_total": "\n💰 +{n} {cur}", "harv_none": "Nothing to harvest yet 🌱", "harv_done": "Done!",
        "nothing_empty": "Your plots are empty 🌱 Type “plant” (if you have seeds) or visit /shop.",
        "nothing_wait": "Nothing is ripe yet 🌱 Next harvest: {t}",
        "pr_nofree": "All plots are busy. Type “harvest” or buy more plots: /farm → 📐 Plots",
        "pr_noseeds_crop": "No seeds: {em} {name}. Buy some in the shop: /shop",
        "pr_noseeds": "No seeds. Buy some in the shop: /shop",
        "pr_planted": "🌱 <b>Planted:</b> {s}\nTotal: {total} · free plots: {free}",
        "pr_more": "…and {n} more", "pr_left": "\nSeeds left: {n}", "pr_first": "\nThe first will ripen in {t}",
        "prof_plots": "Plots: <b>{n}</b>/{max}", "prof_notify_on": "🔔 Notifications: on",
        "prof_notify_off": "🔕 Notifications: off", "prof_lang": "🌐 Language: {name}",
        "prof_heavy": "⚖️ Weight record: {em} {name} — {w}", "prof_muts": "🧬 Mutations: {s}",
        "prof_collected": "📦 Harvested (top):", "prof_row": "{em} {name}: seeds {seeds} | harvested {h}",
        "prof_empty": "Nothing yet",
        "tops_title": "🏆 <b>Leaderboards</b>",
        "scope_chat": "💬 Chat leaderboard “{title}”", "scope_all": "🌍 Global leaderboard",
        "top_v_title": "💎 <b>Top by {cur}</b>", "top_h_title": "⚖️ <b>Heaviest fruits</b>",
        "top_c_title": "{em} <b>Top by {name}</b>", "top_empty": "Nothing yet",
        "top_chat_empty": "Nothing yet. Tap any bot button or type “harvest” in this chat — and you're on the chat leaderboard.",
        "top_n": "{n} pcs", "top_none": "No",
        "help": ("ℹ️ <b>How to play</b>\n\nBuy seeds 🛒 → plant 🌱 → harvest 🧺 → get {cur}.\n"
                 "⌨️ You can just type in the chat: “harvest” and “plant” (or “plant carrot 5”).\n"
                 "💸 Transfer: reply to a player's message and type “give 100” or /pay @username 100.\n"
                 "🐛 Garden minigame: /garden\n"
                 "🎰 Casino for Vaimiks: /casino 100 or “casino 100”\n"
                 "🔔 The bot messages you when your crops are ripe (turn off: /notify).\n"
                 "🏆 In groups there are two leaderboards: the chat's and the global one.\n"
                 "The shop goes from cheap to expensive: further on, seeds cost more and take longer to grow, but the harvest pays more.\n\n"
                 "⚖️ The heavier the fruit, the more it's worth (giants up to ×3 exist).\n\n"
                 "🧬 <b>Mutations</b> (price × · chance):\n{muts}\n\n"
                 "Plots: {start} at the start, up to {max} · crops: {n}"),
        "stats": "📊 Players in database: <b>{p}</b>\n🌱 Plots planted: {g}\n💾 Database file: {kb} KB",
        "notify_on_msg": "🔔 Ripe-crop notifications are on", "notify_off_msg": "🔕 Notifications are off",
        "notify_on_alert": "🔔 On", "notify_off_alert": "🔕 Off",
        "ready_text": "🌱 {who}your crops are ripe!\n{items}\nPlots ready: <b>{n}</b>\nType “harvest” or tap the button.",
        "ready_more": "…and {n} more",
        "lang_pick": "🌐 Выбери язык / Choose language / Обери мову", "lang_set": "✅ Language: {name}",
        "cmd_start": "🌱 Start / menu", "cmd_farm": "🌾 Farm", "cmd_shop": "🛒 Shop", "cmd_balance": "👤 Profile",
        "cmd_top": "🏆 Leaderboards", "cmd_help": "ℹ️ Help", "cmd_notify": "🔔 Notifications on/off", "cmd_lang": "🌐 Language",
        "bot_desc": ("🌱 Ogorodnik — a farm right in Telegram!\n\nBuy seeds, plant, wait for the harvest and earn 💎 Vaimiks. "
                     "{n} crops: from radish to cosmic melon. Every fruit has its own weight, and mutations multiply the price up to ×100 ⚡\n\n"
                     "Just type “harvest” and “plant” in the chat — the bot will message you when your crops are ripe. Up to 1000 plots, chat and global leaderboards.\n\n"
                     "Tap “Start” 👇"),
        "bot_short": "🌱 A farm in Telegram: plant, harvest, catch ×100 mutations and climb the top. Type “harvest”!",
    },
    "uk": {
        "cur": "Ваймики", "u_g": "г", "u_kg": "кг",
        "dur_min": "{m} хв", "dur_hm": "{h}г {m}хв", "dur_h": "{h}г",
        "t_ready": "✅ Готово!", "t_ms": "{m}хв {s}с", "t_hm": "{h}г {m}хв",
        "b_farm": "🌾 Ферма", "b_harvest": "🧺 Зібрати ({n})", "b_harvest0": "🧺 Зібрати",
        "b_shop": "🛒 Магазин", "b_plant": "🌱 Посадити", "b_profile": "👤 Профіль", "b_tops": "🏆 Топи",
        "b_help": "ℹ️ Допомога", "b_menu": "◀️ Меню", "b_back": "◀️ Назад", "b_back_farm": "◀️ Ферма",
        "b_plots": "📐 Грядки", "b_refresh": "🔄 Оновити", "b_to_shop": "🛒 До магазину",
        "b_to_list": "◀️ До списку", "b_to_tops": "◀️ До топів", "b_home": "🏠 Меню",
        "b_all": "Усі ({n})", "b_max": "Макс ({n})", "b_plots_max": "Макс +{a}",
        "b_plant_this": "🌱 Посадити (насіння: {n})",
        "b_notify_on": "🔔 Сповіщення: увімк", "b_notify_off": "🔕 Сповіщення: вимк", "b_lang": "🌐 Мова",
        "b_top_money": "💎 Топ Ваймиків", "b_top_heavy": "⚖️ Найважчі",
        "b_scope_chat": "💬 Чат", "b_scope_all": "🌍 Загальний",
        "not_yours": "⛔ Це кнопки іншого гравця. Відкрий /start у себе.",
        "no_crop": "Немає такої культури", "err_generic": "⚠️ Щось пішло не так, спробуй ще раз",
        "menu_head": "🏠 <b>Головне меню</b>", "menu_plots": "🌾 Грядок: {n}/{limit}", "menu_ready": "🧺 готово: <b>{n}</b>",
        "start_intro": "🌾 <b>Ферма Ваймиків</b>\nСаджай, збирай, заробляй 💎. Плоди бувають важкими та мутованими ✨\n\n",
        "farm_title": "🌾 <b>Твоя ферма</b>  ({n}/{limit} грядок)\n",
        "farm_empty": "Грядки порожні. Натисни «Посадити».",
        "st_ready": "✅ готово", "st_mixed": "✅ {rd} · ⏳ {t}", "st_wait": "⏳ {t}",
        "farm_more": "…і ще {n} культур",
        "farm_ready_total": "\n🎉 Готово до збору: <b>{n}</b>",
        "farm_free": "\nВільних грядок: <b>{n}</b>", "farm_next": "Наступна грядка: {price}",
        "plant_title": "🌱 <b>Садіння</b>\nВільних грядок: <b>{free}</b>",
        "plant_noseeds": "\n\nНасіння немає — купи в магазині.",
        "plant_crop": "{em} <b>{name}</b>\n{dur} · {ymin}–{ymax} шт · насіння {seeds} · грядок {free}\n\nСкільки посадити?",
        "plant_none": "Немає насіння чи вільних грядок!", "plant_bad": "Не можна посадити",
        "plant_bad_n": "Не можна посадити стільки", "plant_alert": "Посаджено {n} × {em} {name}!",
        "shop_head": "🛒 <b>Магазин</b> · {coins}\n{a}–{b} з {n} · чим далі, тим вигідніше · 🔒 не вистачає",
        "seed_title": "{em} <b>{name}</b> — №{i} з {n}",
        "seed_l1": "Насінина <b>{price}</b> · у тебе {coins}",
        "seed_l2": "{dur} · {ymin}–{ymax} шт · плід ≈ {val} · ~{w}",
        "seed_l3": "З грядки ≈ {pay} + бонуси ваги та мутацій",
        "seed_short": "\nНе вистачає {x}", "seed_ask": "\nСкільки купити?",
        "buy_note": "✅ Куплено: {n} шт за {cost}", "buy_alert": "+{n} {em} {name} за {cost}!",
        "buy_nomoney": "Недостатньо Ваймиків!", "buy_bad": "Не можна купити",
        "plots_head": "📐 <b>Грядки</b>: {n}/{max} · {coins}", "plots_next": "Наступна: {price}",
        "plots_short": "Не вистачає {x}", "plots_can": "Можна купити: {n}",
        "plots_max": "Це максимум грядок 🎉", "plots_note": "✅ Куплено {k} за {cost}",
        "plots_alert": "+{k} грядок!", "plots_bad": "Не можна купити стільки грядок",
        "plots_need": "Потрібно {need}, у тебе {have}",
        "harv_title": "🧺 <b>Врожай зібрано!</b>\n", "harv_more": "…і ще {n} культур",
        "harv_muts": "\n🧬 Мутації: {s}", "harv_best": "\n🏅 <b>Найкращі плоди:</b>",
        "harv_total": "\n💰 +{n} {cur}", "harv_none": "Ще нічого збирати 🌱", "harv_done": "Готово!",
        "nothing_empty": "На грядках порожньо 🌱 Напиши «посадити» (якщо є насіння) або зазирни в /shop.",
        "nothing_wait": "Поки що нічого не дозріло 🌱 Найближчий врожай: {t}",
        "pr_nofree": "Усі грядки зайняті. Напиши «збір» або купи ще грядок: /farm → 📐 Грядки",
        "pr_noseeds_crop": "Немає насіння: {em} {name}. Купи в магазині: /shop",
        "pr_noseeds": "Насіння немає. Купи в магазині: /shop",
        "pr_planted": "🌱 <b>Посаджено:</b> {s}\nУсього: {total} · вільних грядок: {free}",
        "pr_more": "…і ще {n}", "pr_left": "\nНасіння залишилось: {n}", "pr_first": "\nПерші дозріють через {t}",
        "prof_plots": "Грядок: <b>{n}</b>/{max}", "prof_notify_on": "🔔 Сповіщення: увімк",
        "prof_notify_off": "🔕 Сповіщення: вимк", "prof_lang": "🌐 Мова: {name}",
        "prof_heavy": "⚖️ Рекорд ваги: {em} {name} — {w}", "prof_muts": "🧬 Мутації: {s}",
        "prof_collected": "📦 Зібрано (топ):", "prof_row": "{em} {name}: насіння {seeds} | зібрано {h}",
        "prof_empty": "Поки порожньо",
        "tops_title": "🏆 <b>Топи</b>",
        "scope_chat": "💬 Топ чату «{title}»", "scope_all": "🌍 Загальний топ",
        "top_v_title": "💎 <b>Топ за {cur}</b>", "top_h_title": "⚖️ <b>Найважчі плоди</b>",
        "top_c_title": "{em} <b>Топ за {name}</b>", "top_empty": "Поки порожньо",
        "top_chat_empty": "Поки порожньо. Натисни будь-яку кнопку бота або напиши «збір» у цьому чаті — і ти в топі чату.",
        "top_n": "{n} шт", "top_none": "Ні",
        "help": ("ℹ️ <b>Як грати</b>\n\nКупи насіння 🛒 → посади 🌱 → збери 🧺 → отримай {cur}.\n"
                 "⌨️ Можна просто писати в чат: «збір» і «посадити» (або «посадити морква 5»).\n"
                 "💸 Переказ: відповідай на повідомлення гравця й пиши «дати 100» або /pay @нік 100.\n"
                 "🐛 Міні-гра на грядці: /garden\n"
                 "🎰 Казино на Ваймики: /casino 100 або «казино 100»\n"
                 "🔔 Бот сам напише, коли врожай дозріє (вимкнути: /notify).\n"
                 "🏆 У групах є два топи: чату й загальний.\n"
                 "Магазин іде від дешевого до дорогого: далі — дорожче насіння й довше ростуть, зате врожай вигідніший.\n\n"
                 "⚖️ Чим важчий плід, тим він дорожчий (бувають велетні до ×3).\n\n"
                 "🧬 <b>Мутації</b> (×до ціни · шанс):\n{muts}\n\n"
                 "Грядок: {start} на початку, максимум {max} · культур: {n}"),
        "stats": "📊 Гравців у базі: <b>{p}</b>\n🌱 Грядок засаджено: {g}\n💾 Файл бази: {kb} КБ",
        "notify_on_msg": "🔔 Сповіщення про стиглий врожай увімкнено", "notify_off_msg": "🔕 Сповіщення вимкнено",
        "notify_on_alert": "🔔 Увімкнено", "notify_off_alert": "🔕 Вимкнено",
        "ready_text": "🌱 {who}врожай дозрів!\n{items}\nГотово грядок: <b>{n}</b>\nНапиши «збір» або натисни кнопку.",
        "ready_more": "…і ще {n}",
        "lang_pick": "🌐 Выбери язык / Choose language / Обери мову", "lang_set": "✅ Мова: {name}",
        "cmd_start": "🌱 Старт / меню", "cmd_farm": "🌾 Ферма", "cmd_shop": "🛒 Магазин", "cmd_balance": "👤 Профіль",
        "cmd_top": "🏆 Топи", "cmd_help": "ℹ️ Допомога", "cmd_notify": "🔔 Сповіщення увімк/вимк", "cmd_lang": "🌐 Мова",
        "bot_desc": ("🌱 Огородник — ферма прямо в Телеграмі!\n\nКупуй насіння, саджай, чекай врожай і заробляй 💎 Ваймики. "
                     "{n} культур: від редиски до космічної дині. У кожного плоду своя вага, а ще бувають мутації з множником до ×100 ⚡\n\n"
                     "Пиши «збір» і «посадити» прямо в чат — бот сам напише, коли врожай дозріє. До 1000 грядок, топ чату й загальний топ.\n\n"
                     "Натискай «Запустити» 👇"),
        "bot_short": "🌱 Ферма в Телеграмі: саджай, збирай, лови мутації ×100 і лізь у топ. Пиши «збір»!",
    },
}

STR["ru"].update({
    "cmd_pay": "💸 Перевести Ваймики",
    "cmd_garden": "🐛 Мини-игра: вредители", "b_garden": "🐛 Вредители",
    "cmd_casino": "🎰 Казино (слоты)", "b_casino": "🎰 Казино",
    "pay_usage": "💸 Ответь на сообщение игрока и напиши «дать 100» (или «перевести 100»), либо /pay @ник 100",
    "pay_nobody": "Не нашёл, кому переводить. Ответь на сообщение игрока или укажи @ник игрока, который уже играет.",
    "pay_self": "Себе переводить нельзя 🙂",
    "pay_nomoney": "Не хватает Ваймиков: нужно {need}, у тебя {have}",
    "pay_ok": "💸 Переведено игроку {to}: {amount}\nОстаток: {left}",
    "pay_got": "💸 {frm} перевёл(а) тебе {amount}",
})
STR["en"].update({
    "cmd_pay": "💸 Send Vaimiks",
    "cmd_garden": "🐛 Minigame: pests", "b_garden": "🐛 Pests",
    "cmd_casino": "🎰 Casino (slots)", "b_casino": "🎰 Casino",
    "pay_usage": "💸 Reply to a player's message and type “give 100” (or “pay 100”), or use /pay @username 100",
    "pay_nobody": "Can't find who to send to. Reply to a player's message or give the @username of someone who already plays.",
    "pay_self": "You can't send to yourself 🙂",
    "pay_nomoney": "Not enough Vaimiks: need {need}, you have {have}",
    "pay_ok": "💸 Sent to {to}: {amount}\nLeft: {left}",
    "pay_got": "💸 {frm} sent you {amount}",
})
STR["uk"].update({
    "cmd_pay": "💸 Переказати Ваймики",
    "cmd_garden": "🐛 Міні-гра: шкідники", "b_garden": "🐛 Шкідники",
    "cmd_casino": "🎰 Казино (слоти)", "b_casino": "🎰 Казино",
    "pay_usage": "💸 Відповідай на повідомлення гравця й пиши «дати 100» (або «переказати 100»), або /pay @нік 100",
    "pay_nobody": "Не знайшов, кому переказувати. Відповідай на повідомлення гравця або вкажи @нік гравця, який уже грає.",
    "pay_self": "Собі переказувати не можна 🙂",
    "pay_nomoney": "Не вистачає Ваймиків: потрібно {need}, у тебе {have}",
    "pay_ok": "💸 Переказано гравцю {to}: {amount}\nЗалишок: {left}",
    "pay_got": "💸 {frm} переказав(ла) тобі {amount}",
})

_lang_cache = {}


def detect_lang(user) -> str:
    """Язык нового игрока по языку его Телеграма (русскоязычным и неизвестным — русский)."""
    code = (getattr(user, "language_code", None) or "ru").lower()
    if code.startswith("uk"):
        return "uk"
    if code.startswith(("ru", "be", "kk", "ky", "uz", "tg", "hy", "az", "ka", "tt")):
        return "ru"
    return "en"


def lang_of(uid) -> str:
    if isinstance(uid, str):
        return uid if uid in LANGS else "ru"
    lang = _lang_cache.get(uid)
    if lang is None:
        row = db.execute("SELECT lang FROM players WHERE user_id = ?", (uid,)).fetchone()
        lang = row["lang"] if row is not None and row["lang"] in LANGS else "ru"
        _lang_cache[uid] = lang
    return lang


def tr(who_, key: str, /, **kw) -> str:
    """Текст на языке игрока (who_ — id игрока или код языка). Нет перевода — берём русский."""
    s = STR.get(lang_of(who_), STR["ru"]).get(key)
    if s is None:
        s = STR["ru"][key]
    return s.format(**kw) if kw else s


def set_lang(uid: int, lang: str):
    db.execute("UPDATE players SET lang = ? WHERE user_id = ?", (lang, uid))
    db.commit()
    _lang_cache[uid] = lang


def cn(who, key: str) -> str:
    """Название культуры на языке игрока."""
    return CROP_NAMES[key][lang_of(who)]


def mn(who, key: str) -> str:
    """Название мутации на языке игрока."""
    return MUT_NAMES[key][lang_of(who)]


def fmt_weight(kg: float, who) -> str:
    if kg < 1:
        return f"{kg * 1000:.0f} {tr(who, 'u_g')}"
    return f"{kg:.2f} {tr(who, 'u_kg')}"


def fmt_minutes(seconds, who) -> str:
    m = int(seconds // 60)
    if m >= 60:
        return tr(who, "dur_hm", h=m // 60, m=m % 60) if m % 60 else tr(who, "dur_h", h=m // 60)
    return tr(who, "dur_min", m=m)


def format_time(seconds: float, who) -> str:
    if seconds <= 0:
        return tr(who, "t_ready")
    mins, secs = int(seconds // 60), int(seconds % 60)
    if mins >= 60:
        return tr(who, "t_hm", h=mins // 60, m=mins % 60)
    return tr(who, "t_ms", m=mins, s=secs)


# ==================== БАЗА ДАННЫХ ====================
dp = Dispatcher()

# База лежит в DATA_DIR: на Bothost папка /app/data не стирается при «Обновить из Git».
DATA_DIR = os.environ.get("DATA_DIR", "/app/data")
try:
    os.makedirs(DATA_DIR, exist_ok=True)
except OSError:          # например, локально нет прав на /app — кладём рядом с main.py
    DATA_DIR = "."
DB_PATH = os.path.join(DATA_DIR, "game.db")

# Старые версии называли файл game_<хэш токена>.db. Если ты загрузил такой файл в DATA_DIR
# (или он лежит рядом с main.py) — подхватываем и переименовываем, чтобы игроки не потерялись.
if not os.path.exists(DB_PATH):
    _old_dbs = sorted(
        glob.glob(os.path.join(DATA_DIR, "game_*.db")) + glob.glob("game_*.db"),
        key=os.path.getmtime,
    )
    if _old_dbs:
        shutil.copy2(_old_dbs[-1], DB_PATH)

# Копии базы лежат в DATA_DIR/backups (их можно скачать через файловый менеджер).
BACKUP_DIR = os.path.join(DATA_DIR, "backups")
BACKUP_KEEP = 8


def make_backup(conn=None) -> str:
    """Копия базы. Для открытой базы используем sqlite backup API — он безопасен, пока бот работает."""
    os.makedirs(BACKUP_DIR, exist_ok=True)
    t = time.time()
    path = os.path.join(BACKUP_DIR, time.strftime("game_%Y%m%d_%H%M%S", time.localtime(t)) + f"_{int(t % 1 * 1000):03d}.db")
    if conn is None:
        shutil.copy2(DB_PATH, path)
    else:
        dst = sqlite3.connect(path)
        try:
            conn.backup(dst)
        finally:
            dst.close()
    old = sorted(glob.glob(os.path.join(BACKUP_DIR, "game_*.db")), key=os.path.getmtime)
    for f in old[:-BACKUP_KEEP]:
        try:
            os.remove(f)
        except OSError:
            pass
    return path


# на старте — копия ДО миграций (если свежей копии за последние полчаса ещё нет)
try:
    if os.path.exists(DB_PATH) and os.path.getsize(DB_PATH) > 0:
        _recent = [f for f in glob.glob(os.path.join(BACKUP_DIR, "game_*.db"))
                   if time.time() - os.path.getmtime(f) < 1800]
        if not _recent:
            make_backup()
except OSError as _e:
    logging.warning("Не удалось сделать стартовую копию базы: %s", _e)

db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row

db.execute("""
    CREATE TABLE IF NOT EXISTS players (
        user_id     INTEGER PRIMARY KEY,
        name        TEXT NOT NULL,
        vaimiki     INTEGER NOT NULL DEFAULT 0,
        plots_limit INTEGER NOT NULL DEFAULT 3,
        notify      INTEGER NOT NULL DEFAULT 1,
        lang        TEXT NOT NULL DEFAULT 'ru'
    )
""")
db.execute("""
    CREATE TABLE IF NOT EXISTS inventory (
        user_id     INTEGER,
        crop_key    TEXT,
        seeds       INTEGER NOT NULL DEFAULT 0,
        harvested   INTEGER NOT NULL DEFAULT 0,
        best_weight REAL NOT NULL DEFAULT 0,
        PRIMARY KEY (user_id, crop_key)
    )
""")
db.execute("""
    CREATE TABLE IF NOT EXISTS plots (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id    INTEGER,
        crop_key   TEXT,
        planted_at REAL,
        ready_at   REAL,
        notified   INTEGER NOT NULL DEFAULT 0
    )
""")
# сколько мутаций каждого вида нашёл игрок
db.execute("""
    CREATE TABLE IF NOT EXISTS mutation_log (
        user_id      INTEGER,
        mutation_key TEXT,
        count        INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (user_id, mutation_key)
    )
""")
# группы, где игрок пользовался ботом: туда бот пишет, что урожай созрел
db.execute("""
    CREATE TABLE IF NOT EXISTS user_chats (
        user_id INTEGER,
        chat_id INTEGER,
        PRIMARY KEY (user_id, chat_id)
    )
""")
db.execute("CREATE INDEX IF NOT EXISTS idx_plots_user ON plots (user_id)")
db.commit()


def _add_column_if_missing(table: str, column: str, ddl: str):
    cols = [r["name"] for r in db.execute(f"PRAGMA table_info({table})")]
    if column not in cols:
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
        db.commit()


# миграции для баз, созданных старыми версиями бота
_add_column_if_missing("players", "plots_limit", "INTEGER NOT NULL DEFAULT 3")
_add_column_if_missing("inventory", "best_weight", "REAL NOT NULL DEFAULT 0")
_add_column_if_missing("players", "notify", "INTEGER NOT NULL DEFAULT 1")
_add_column_if_missing("players", "username", "TEXT NOT NULL DEFAULT ''")
_add_column_if_missing("players", "lang", "TEXT NOT NULL DEFAULT 'ru'")   # старые игроки остаются на русском
if "notified" not in [r["name"] for r in db.execute("PRAGMA table_info(plots)")]:
    db.execute("ALTER TABLE plots ADD COLUMN notified INTEGER NOT NULL DEFAULT 0")
    db.execute("UPDATE plots SET notified = 1 WHERE ready_at <= ?", (time.time(),))  # о давно созревшем не пишем
    db.commit()

REFUND_PLANT = 20   # Ваймиков за посаженную грядку убранной культуры
REFUND_SEED = 5     # Ваймиков за семя убранной культуры


def migrate_removed_crops():
    """Культур стало меньше: убираем старые из базы, а игрокам возвращаем Ваймики."""
    marks = ",".join("?" * len(CROPS))
    keys = tuple(CROPS)
    refunds = {}
    for r in db.execute(
        f"SELECT user_id, COUNT(*) AS n FROM plots WHERE crop_key NOT IN ({marks}) GROUP BY user_id", keys
    ):
        refunds[r["user_id"]] = refunds.get(r["user_id"], 0) + r["n"] * REFUND_PLANT
    for r in db.execute(
        f"SELECT user_id, SUM(seeds) AS n FROM inventory WHERE crop_key NOT IN ({marks}) GROUP BY user_id", keys
    ):
        refunds[r["user_id"]] = refunds.get(r["user_id"], 0) + (r["n"] or 0) * REFUND_SEED
    for user_id, coins in refunds.items():
        db.execute("UPDATE players SET vaimiki = vaimiki + ? WHERE user_id = ?", (coins, user_id))
    db.execute(f"DELETE FROM plots WHERE crop_key NOT IN ({marks})", keys)
    db.execute(f"DELETE FROM inventory WHERE crop_key NOT IN ({marks})", keys)
    db.commit()


migrate_removed_crops()

def ensure_player(user) -> bool:
    """Заносит игрока в базу, если его там ещё нет. True — если игрок новый."""
    row = db.execute("SELECT name, username FROM players WHERE user_id = ?", (user.id,)).fetchone()
    uname = (user.username or "").lower()
    if row is None:
        lang = detect_lang(user)
        db.execute(
            "INSERT INTO players (user_id, name, username, vaimiki, plots_limit, lang) VALUES (?, ?, ?, ?, ?, ?)",
            (user.id, user.full_name, uname, START_VAIMIKI, START_PLOTS, lang)
        )
        _lang_cache[user.id] = lang
        for crop in CROPS:
            db.execute(
                "INSERT OR IGNORE INTO inventory (user_id, crop_key, seeds, harvested) VALUES (?, ?, ?, 0)",
                (user.id, crop, START_SEEDS.get(crop, 0))
            )
        db.commit()
        logging.info("Новый игрок в базе: %s (id %s)", user.full_name, user.id)
        return True
    if row["name"] != user.full_name or row["username"] != uname:
        db.execute("UPDATE players SET name = ?, username = ? WHERE user_id = ?", (user.full_name, uname, user.id))
        db.commit()
    return False


# ---------- слова в чате вместо кнопок ----------
HARVEST_WORDS = {"сбор", "собрать", "собери", "збір", "зібрати", "збери", "harvest", "collect"}
PLANT_WORDS = {"посадить", "посади", "посадка", "сажай", "посадити", "саджай", "plant", "sow"}
PAY_WORDS = {"перевести", "перевод", "передать", "дать", "дай", "дати", "переказати", "pay", "give", "send", "transfer"}
CURRENCY_WORDS = {"ваймик", "ваймика", "ваймики", "ваймиков", "ваймиків", "vaimik", "vaimiks", "💎"}
KNOWN_COMMANDS = {"start", "help", "farm", "shop", "balance", "top", "stats", "notify", "lang", "pay", "garden", "casino", "slots"}


def _norm(text: str) -> str:
    return text.strip().lower().replace("ё", "е")


# названия культур на всех языках: «посадить carrot», «посадити морква», «посадить морковь»
CROP_BY_NAME = {_norm(n): k for k in CROP_ORDER for n in CROP_NAMES[k].values()}


def find_crop(name: str):
    """Название культуры из текста -> ключ (точно или по началу слова, если подходит ровно одна)."""
    name = _norm(name)
    if name in CROP_BY_NAME:
        return CROP_BY_NAME[name]
    if len(name) >= 3:
        hits = {k for n, k in CROP_BY_NAME.items() if n.startswith(name)}
        if len(hits) == 1:
            return hits.pop()
    return None


def parse_text_command(text):
    """«сбор» -> ("harvest", None, None); «посадить [культура] [число]» -> ("plant", ключ|None, число|None).
    Всё остальное (обычная болтовня в чате) -> None."""
    if not text:
        return None
    words = [w.strip(".,!?:;") for w in _norm(text).split()]
    words = [w for w in words if w]
    if not words:
        return None
    if words[0] in HARVEST_WORDS:
        return ("harvest", None, None) if len(words) == 1 else None
    if words[0] in PAY_WORDS:
        # «дать 100», «перевести 100 @ник» -> ("pay", ник|None, сумма); без суммы — обычная болтовня
        amount = target = None
        for w in words[1:]:
            if w.isdigit() and amount is None:
                amount = int(w)
            elif w.startswith("@") and len(w) > 1 and target is None:
                target = w[1:]
            elif w not in CURRENCY_WORDS:
                return None
        return ("pay", target, amount) if amount else None
    if words[0] in PLANT_WORDS:
        limit = None
        name_words = []
        for w in words[1:]:
            if w.isdigit() and limit is None:
                limit = int(w)
            else:
                name_words.append(w)
        if limit is not None and limit < 1:
            limit = None
        if not name_words:
            return ("plant", None, limit)
        crop = find_crop(" ".join(name_words))
        return ("plant", crop, limit) if crop else None
    return None


def is_game_message(text) -> bool:
    """Сообщение адресовано игре: наша команда или слово «сбор»/«посадить»."""
    if not text:
        return False
    if text.startswith("/"):
        parts = text[1:].split()
        return bool(parts) and parts[0].split("@")[0].lower() in KNOWN_COMMANDS
    return parse_text_command(text) is not None


_known_chats = set()


def remember_chat(user, chat):
    """Запоминаем группу, где игрок пользуется ботом (личный чат запоминать не нужно — он равен id игрока)."""
    if chat is None or chat.id == user.id or getattr(chat, "type", "") == "private":
        return
    key = (user.id, chat.id)
    if key in _known_chats:
        return
    db.execute("INSERT OR IGNORE INTO user_chats (user_id, chat_id) VALUES (?, ?)", key)
    db.commit()
    _known_chats.add(key)


class RegisterMiddleware(BaseMiddleware):
    """Игра сначала записывает игрока в базу (и запоминает чат), потом идёт к обработчику.
    Обычная болтовня в группах игроков не создаёт: для сообщений нужна команда или слово «сбор»/«посадить»."""

    def __init__(self, only_game_texts: bool):
        self.only_game_texts = only_game_texts

    async def __call__(self, handler, event, data):
        user = getattr(event, "from_user", None)
        if user is not None and not user.is_bot:
            if not self.only_game_texts or is_game_message(getattr(event, "text", None)):
                ensure_player(user)
                chat = getattr(event, "chat", None) or getattr(getattr(event, "message", None), "chat", None)
                remember_chat(user, chat)
        return await handler(event, data)


dp.message.outer_middleware(RegisterMiddleware(only_game_texts=True))
dp.callback_query.outer_middleware(RegisterMiddleware(only_game_texts=False))


def get_player(user_id: int):
    return db.execute("SELECT * FROM players WHERE user_id = ?", (user_id,)).fetchone()


def get_inventory(user_id: int) -> dict:
    rows = db.execute(
        "SELECT crop_key, seeds, harvested, best_weight FROM inventory WHERE user_id = ?", (user_id,)
    ).fetchall()
    result = {k: {"seeds": 0, "harvested": 0, "best_weight": 0.0} for k in CROPS}
    for r in rows:
        if r["crop_key"] in result:
            result[r["crop_key"]] = {
                "seeds": r["seeds"], "harvested": r["harvested"], "best_weight": r["best_weight"],
            }
    return result


def get_plots(user_id: int):
    return db.execute(
        "SELECT * FROM plots WHERE user_id = ? ORDER BY planted_at", (user_id,)
    ).fetchall()


def count_plots(user_id: int) -> int:
    return db.execute("SELECT COUNT(*) FROM plots WHERE user_id = ?", (user_id,)).fetchone()[0]


def count_ready(user_id: int) -> int:
    return db.execute(
        "SELECT COUNT(*) FROM plots WHERE user_id = ? AND ready_at <= ?", (user_id, time.time())
    ).fetchone()[0]


def save_harvest(user_id: int, plot_ids, res: dict):
    """Записывает результат сбора в базу. Без await внутри — сбор атомарный."""
    db.executemany("DELETE FROM plots WHERE id = ?", [(pid,) for pid in plot_ids])
    for crop, d in res["crops"].items():
        db.execute(
            "INSERT OR IGNORE INTO inventory (user_id, crop_key, seeds, harvested) VALUES (?, ?, 0, 0)",
            (user_id, crop)
        )
        db.execute(
            "UPDATE inventory SET harvested = harvested + ?, best_weight = MAX(best_weight, ?) "
            "WHERE user_id = ? AND crop_key = ?",
            (d["amt"], d["best_w"], user_id, crop)
        )
    for mut, n in res["muts"].items():
        db.execute(
            "INSERT OR IGNORE INTO mutation_log (user_id, mutation_key, count) VALUES (?, ?, 0)",
            (user_id, mut)
        )
        db.execute(
            "UPDATE mutation_log SET count = count + ? WHERE user_id = ? AND mutation_key = ?",
            (n, user_id, mut)
        )
    db.execute("UPDATE players SET vaimiki = vaimiki + ? WHERE user_id = ?", (res["total"], user_id))
    db.commit()


def esc(text) -> str:
    """Экранируем имена игроков, чтобы <b> в имени не ломал сообщение."""
    return html.escape(str(text))


# ==================== ЗАЩИТА КНОПОК ====================
def own_cb(data: str, user_id: int) -> str:
    """callback_data с привязкой к игроку — чужие нажатия не сработают."""
    return f"{data}|{user_id}"


def parse_own(c) -> tuple:
    """Вернёт (payload, ok). ok=False если кнопку нажал не тот игрок."""
    raw = c.data or ""
    if "|" not in raw:
        return raw, True  # старые кнопки без uid — разрешаем только себе через from_user
    payload, sid = raw.rsplit("|", 1)
    try:
        owner = int(sid)
    except ValueError:
        return payload, False
    if owner != c.from_user.id:
        return payload, False
    return payload, True


async def safe_edit(c: CallbackQuery, text: str, kb: InlineKeyboardMarkup = None):
    """edit_text, который не падает, если текст не изменился (например, «Обновить»)."""
    try:
        await c.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    except TelegramBadRequest as e:
        if "message is not modified" not in str(e):
            raise



# ==================== ЭКРАНЫ (текст + кнопки) ====================
SHOP_PER_PAGE = 10
SHOP_PAGES = (len(CROP_ORDER) + SHOP_PER_PAGE - 1) // SHOP_PER_PAGE
TOP_CROPS = ["carrot", "strawberry", "tomato", "watermelon", "potato", "grape", "peanut", "almond"]


def ce(key: str) -> str:
    """Эмодзи культуры."""
    return CROPS[key][1]


def in_group(chat) -> bool:
    return chat is not None and getattr(chat, "type", "private") != "private"


def amount_options(max_a: int) -> list:
    """Какие количества предложить: 1, 5, 10, 25, 100 (сколько влезает) и «всё»."""
    opts = [a for a in (1, 5, 10, 25, 100) if a <= max_a]
    if max_a > 1 and max_a not in opts:
        opts.append(max_a)
    return opts


def menu_view(uid: int):
    p = get_player(uid)
    ready = count_ready(uid)
    line = tr(uid, "menu_plots", n=count_plots(uid), limit=p["plots_limit"])
    if ready:
        line += "  ·  " + tr(uid, "menu_ready", n=ready)
    return f"{tr(uid, 'menu_head')}\n{money(p['vaimiki'])}  ·  {line}", main_kb(uid)


def main_kb(uid: int) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    ready = count_ready(uid)
    harvest = tr(uid, "b_harvest", n=ready) if ready else tr(uid, "b_farm")
    b.row(
        InlineKeyboardButton(text=harvest, callback_data=own_cb("harvest" if ready else "farm", uid)),
        InlineKeyboardButton(text=tr(uid, "b_shop"), callback_data=own_cb("shop", uid)),
    )
    b.row(
        InlineKeyboardButton(text=tr(uid, "b_plant"), callback_data=own_cb("plant_menu", uid)),
        InlineKeyboardButton(text=tr(uid, "b_profile"), callback_data=own_cb("profile", uid)),
    )
    b.row(
        InlineKeyboardButton(text=tr(uid, "b_tops"), callback_data=own_cb("tops", uid)),
        InlineKeyboardButton(text=tr(uid, "b_help"), callback_data=own_cb("help", uid)),
    )
    extra = []
    if GARDEN_ON:
        extra.append(InlineKeyboardButton(text=tr(uid, "b_garden"), callback_data=own_cb("gg:menu", uid)))
    if CASINO_ON:
        extra.append(InlineKeyboardButton(text=tr(uid, "b_casino"), callback_data=own_cb("cs:menu", uid)))
    if extra:
        b.row(*extra)
    return b.as_markup()


def farm_kb(uid: int, ready: int = 0) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(
        InlineKeyboardButton(text=tr(uid, "b_plant"), callback_data=own_cb("plant_menu", uid)),
        InlineKeyboardButton(
            text=tr(uid, "b_harvest", n=ready) if ready else tr(uid, "b_harvest0"),
            callback_data=own_cb("harvest", uid)
        ),
    )
    b.row(
        InlineKeyboardButton(text=tr(uid, "b_plots"), callback_data=own_cb("buy_plot", uid)),
        InlineKeyboardButton(text=tr(uid, "b_refresh"), callback_data=own_cb("farm", uid)),
    )
    b.row(
        InlineKeyboardButton(text=tr(uid, "b_shop"), callback_data=own_cb("shop", uid)),
        InlineKeyboardButton(text=tr(uid, "b_menu"), callback_data=own_cb("menu", uid)),
    )
    return b.as_markup()


def farm_view(uid: int):
    p = get_player(uid)
    plots = get_plots(uid)
    limit = p["plots_limit"]
    now = time.time()
    lines = [tr(uid, "farm_title", n=len(plots), limit=limit)]
    ready = 0
    if not plots:
        lines.append(tr(uid, "farm_empty"))
    else:
        groups = {}  # культура -> [сколько, готово, сколько до ближайшей]
        for pl in plots:
            if pl["crop_key"] not in CROPS:
                continue
            g = groups.setdefault(pl["crop_key"], [0, 0, None])
            g[0] += 1
            left = pl["ready_at"] - now
            if left <= 0:
                g[1] += 1
                ready += 1
            elif g[2] is None or left < g[2]:
                g[2] = left
        keys = sorted(groups, key=CROP_ORDER.index)
        for key in keys[:30]:
            n, rd, nxt = groups[key]
            if rd == n:
                status = tr(uid, "st_ready")
            elif rd:
                status = tr(uid, "st_mixed", rd=rd, t=format_time(nxt, uid))
            else:
                status = tr(uid, "st_wait", t=format_time(nxt, uid))
            lines.append(f"{ce(key)} {cn(uid, key)} ×{n} — {status}")
        if len(keys) > 30:
            lines.append(tr(uid, "farm_more", n=len(keys) - 30))
        if ready:
            lines.append(tr(uid, "farm_ready_total", n=ready))
    free = limit - len(plots)
    if free:
        lines.append(tr(uid, "farm_free", n=free))
    if limit < MAX_PLOTS_LIMIT:
        lines.append(tr(uid, "farm_next", price=money(plot_price(limit))))
    return "\n".join(lines), farm_kb(uid, ready)


def plant_menu_view(uid: int, page: int = 0):
    inv = get_inventory(uid)
    p = get_player(uid)
    free = p["plots_limit"] - count_plots(uid)
    keys = [k for k in CROP_ORDER if inv[k]["seeds"] > 0]
    per_page = 8
    pages = max(1, (len(keys) + per_page - 1) // per_page)
    page = max(0, min(page, pages - 1))
    text = tr(uid, "plant_title", free=free)
    if not keys:
        text += tr(uid, "plant_noseeds")
    b = InlineKeyboardBuilder()
    for key in keys[page * per_page:(page + 1) * per_page]:
        b.row(InlineKeyboardButton(
            text=f"{ce(key)} {cn(uid, key)} ×{inv[key]['seeds']}",
            callback_data=own_cb(f"pc:{key}", uid)
        ))
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=own_cb(f"plant_page:{page - 1}", uid)))
    if pages > 1:
        nav.append(InlineKeyboardButton(text=f"{page + 1}/{pages}", callback_data=own_cb("noop", uid)))
    if page < pages - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=own_cb(f"plant_page:{page + 1}", uid)))
    if nav:
        b.row(*nav)
    if not keys:
        b.row(InlineKeyboardButton(text=tr(uid, "b_to_shop"), callback_data=own_cb("shop", uid)))
    b.row(
        InlineKeyboardButton(text=tr(uid, "b_back_farm"), callback_data=own_cb("farm", uid)),
        InlineKeyboardButton(text=tr(uid, "b_shop"), callback_data=own_cb("shop", uid)),
    )
    return text, b.as_markup()


def plant_crop_view(uid: int, crop: str):
    """Экран «сколько посадить». Вернёт None, если сажать нечего или некуда."""
    inv = get_inventory(uid)
    free = get_player(uid)["plots_limit"] - count_plots(uid)
    seeds = inv[crop]["seeds"]
    max_can = min(seeds, free)
    if max_can <= 0:
        return None
    _, _, _, grow, ymin, ymax = CROPS[crop]
    text = tr(uid, "plant_crop", em=ce(crop), name=cn(uid, crop), dur=fmt_minutes(grow, uid),
              ymin=ymin, ymax=ymax, seeds=seeds, free=free)
    b = InlineKeyboardBuilder()
    for a in amount_options(max_can):
        label = tr(uid, "b_all", n=a) if (a == max_can and max_can > 1) else str(a)
        b.add(InlineKeyboardButton(text=label, callback_data=own_cb(f"dp:{crop}:{a}", uid)))
    b.adjust(4)
    b.row(InlineKeyboardButton(text=tr(uid, "b_back"), callback_data=own_cb("plant_menu", uid)))
    return text, b.as_markup()


def shop_default_page(coins: int) -> int:
    """Открываем магазин на странице с самой дорогой культурой, которую игрок уже может купить."""
    idx = 0
    for i, key in enumerate(CROP_ORDER):
        if seed_price(key) <= coins:
            idx = i
        else:
            break
    return idx // SHOP_PER_PAGE


def shop_view(uid: int, page: int, note: str = ""):
    page = max(0, min(page, SHOP_PAGES - 1))
    coins = get_player(uid)["vaimiki"]
    start = page * SHOP_PER_PAGE
    end = min(start + SHOP_PER_PAGE, len(CROP_ORDER))
    text = tr(uid, "shop_head", coins=money(coins), a=start + 1, b=end, n=len(CROP_ORDER))
    if note:
        text += f"\n{note}"
    b = InlineKeyboardBuilder()
    for key in CROP_ORDER[start:end]:
        price = seed_price(key)
        lock = "" if coins >= price else " 🔒"
        b.row(InlineKeyboardButton(
            text=f"{ce(key)} {cn(uid, key)} — {fmt_num(price)}{lock}",
            callback_data=own_cb(f"bs:{key}", uid)
        ))
    nav = []
    if page > 1:
        nav.append(InlineKeyboardButton(text="⏮", callback_data=own_cb("sp:0", uid)))
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=own_cb(f"sp:{page - 1}", uid)))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{SHOP_PAGES}", callback_data=own_cb("noop", uid)))
    if page < SHOP_PAGES - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=own_cb(f"sp:{page + 1}", uid)))
    if page < SHOP_PAGES - 2:
        nav.append(InlineKeyboardButton(text="⏭", callback_data=own_cb(f"sp:{SHOP_PAGES - 1}", uid)))
    b.row(*nav)
    b.row(
        InlineKeyboardButton(text=tr(uid, "b_plots"), callback_data=own_cb("buy_plot", uid)),
        InlineKeyboardButton(text=tr(uid, "b_menu"), callback_data=own_cb("menu", uid)),
    )
    return text, b.as_markup()


def seed_view(uid: int, crop: str, note: str = ""):
    _, _, value, grow, ymin, ymax = CROPS[crop]
    idx = CROP_ORDER.index(crop)
    p = get_player(uid)
    seeds = get_inventory(uid)[crop]["seeds"]
    price = seed_price(crop)
    can = min(p["vaimiki"] // price, 1000)
    lines = [tr(uid, "seed_title", em=ce(crop), name=cn(uid, crop), i=idx + 1, n=len(CROP_ORDER))]
    if note:
        lines.append(note)
    lines += [
        tr(uid, "seed_l1", price=money(price), coins=money(p["vaimiki"])),
        tr(uid, "seed_l2", dur=fmt_minutes(grow, uid), ymin=ymin, ymax=ymax, val=money(value),
           w=fmt_weight(BASE_WEIGHT[crop], uid)),
        tr(uid, "seed_l3", pay=money(round(value * (ymin + ymax) / 2))),
    ]
    if can < 1:
        lines.append(tr(uid, "seed_short", x=money(price - p["vaimiki"])))
    else:
        lines.append(tr(uid, "seed_ask"))
    b = InlineKeyboardBuilder()
    for a in amount_options(can):
        label = tr(uid, "b_max", n=a) if (a == can and can > 1) else str(a)
        b.add(InlineKeyboardButton(text=label, callback_data=own_cb(f"db:{crop}:{a}", uid)))
    b.adjust(4)
    if seeds > 0:
        b.row(InlineKeyboardButton(text=tr(uid, "b_plant_this", n=seeds), callback_data=own_cb(f"pc:{crop}", uid)))
    b.row(InlineKeyboardButton(text=tr(uid, "b_to_list"), callback_data=own_cb(f"sp:{idx // SHOP_PER_PAGE}", uid)))
    return "\n".join(lines), b.as_markup()


# ---------- топы: чата и общий ----------
def tops_kb(uid: int, scope: str = "g", group: bool = False) -> InlineKeyboardMarkup:
    scope = "c" if (group and scope == "c") else "g"
    b = InlineKeyboardBuilder()
    if group:
        b.row(
            InlineKeyboardButton(text=("✅ " if scope == "c" else "") + tr(uid, "b_scope_chat"),
                                 callback_data=own_cb("tops:c", uid)),
            InlineKeyboardButton(text=("✅ " if scope == "g" else "") + tr(uid, "b_scope_all"),
                                 callback_data=own_cb("tops:g", uid)),
        )
    b.row(
        InlineKeyboardButton(text=tr(uid, "b_top_money"), callback_data=own_cb(f"top:{scope}:money", uid)),
        InlineKeyboardButton(text=tr(uid, "b_top_heavy"), callback_data=own_cb(f"top:{scope}:heavy", uid)),
    )
    for i in range(0, len(TOP_CROPS), 2):
        b.row(*[
            InlineKeyboardButton(text=f"{ce(k)} {cn(uid, k)}", callback_data=own_cb(f"top:{scope}:{k}", uid))
            for k in TOP_CROPS[i:i + 2]
        ])
    b.row(InlineKeyboardButton(text=tr(uid, "b_menu"), callback_data=own_cb("menu", uid)))
    return b.as_markup()


def back_tops_kb(uid: int, scope: str) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text=tr(uid, "b_to_tops"), callback_data=own_cb(f"tops:{scope}", uid)))
    b.row(InlineKeyboardButton(text=tr(uid, "b_home"), callback_data=own_cb("menu", uid)))
    return b.as_markup()


def scope_line(uid: int, scope: str, chat) -> str:
    if scope == "c":
        return tr(uid, "scope_chat", title=esc(getattr(chat, "title", None) or "—"))
    return tr(uid, "scope_all")


def tops_view(uid: int, chat, scope=None):
    group = in_group(chat)
    scope = "c" if (group and scope in (None, "c")) else "g"
    return f"{tr(uid, 'tops_title')}\n{scope_line(uid, scope, chat)}", tops_kb(uid, scope, group)


def top_rows(kind: str, scope: str, chat_id):
    """Топ-10. scope «c» — только игроки, которые пользовались ботом в этом чате (таблица user_chats)."""
    chat_sql = " AND p.user_id IN (SELECT user_id FROM user_chats WHERE chat_id = ?)" if scope == "c" else ""
    chat_args = (chat_id,) if scope == "c" else ()
    if kind == "money":
        return db.execute(
            f"SELECT p.name, p.vaimiki AS v FROM players p WHERE 1 = 1{chat_sql} "
            f"ORDER BY p.vaimiki DESC LIMIT 10", chat_args).fetchall()
    if kind == "heavy":   # у каждого игрока — только его рекордный плод
        return db.execute(
            f"SELECT p.name, i.crop_key AS crop, MAX(i.best_weight) AS w FROM inventory i "
            f"JOIN players p ON p.user_id = i.user_id WHERE i.best_weight > 0{chat_sql} "
            f"GROUP BY p.user_id ORDER BY w DESC LIMIT 10", chat_args).fetchall()
    return db.execute(
        f"SELECT p.name, i.harvested AS h FROM inventory i JOIN players p ON p.user_id = i.user_id "
        f"WHERE i.crop_key = ? AND i.harvested > 0{chat_sql} ORDER BY i.harvested DESC LIMIT 10",
        (kind,) + chat_args).fetchall()


def top_view(uid: int, chat, scope: str, kind: str):
    group = in_group(chat)
    scope = "c" if (group and scope == "c") else "g"
    rows = top_rows(kind, scope, getattr(chat, "id", None))
    medals = ["🥇", "🥈", "🥉"]
    if kind == "money":
        head = tr(uid, "top_v_title", cur=tr(uid, "cur"))
    elif kind == "heavy":
        head = tr(uid, "top_h_title")
    else:
        head = tr(uid, "top_c_title", em=ce(kind), name=cn(uid, kind))
    lines = [head, scope_line(uid, scope, chat), ""]
    shown = 0
    for r in rows:
        medal = medals[shown] if shown < 3 else f"{shown + 1}."
        if kind == "money":
            lines.append(f"{medal} {esc(r['name'])}: <b>{fmt_num(r['v'])}</b> {CURRENCY_EMOJI}")
        elif kind == "heavy":
            if r["crop"] not in CROPS:
                continue
            lines.append(f"{medal} {esc(r['name'])}: {ce(r['crop'])} {cn(uid, r['crop'])} — "
                         f"<b>{fmt_weight(r['w'], uid)}</b>")
        else:
            lines.append(f"{medal} {esc(r['name'])}: <b>{tr(uid, 'top_n', n=fmt_num(r['h']))}</b>")
        shown += 1
    if shown == 0:
        lines.append(tr(uid, "top_chat_empty" if scope == "c" else "top_empty"))
    return "\n".join(lines), back_tops_kb(uid, scope)


def back_menu_kb(uid: int) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text=tr(uid, "b_menu"), callback_data=own_cb("menu", uid)))
    return b.as_markup()


def profile_kb(uid: int, notify_on) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(
        text=tr(uid, "b_notify_on") if notify_on else tr(uid, "b_notify_off"),
        callback_data=own_cb("notify", uid)
    ))
    b.row(InlineKeyboardButton(text=tr(uid, "b_lang"), callback_data=own_cb("lang", uid)))
    b.row(InlineKeyboardButton(text=tr(uid, "b_menu"), callback_data=own_cb("menu", uid)))
    return b.as_markup()


def lang_kb(uid: int) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    cur = lang_of(uid)
    for code, name in LANGS.items():
        b.row(InlineKeyboardButton(text=("✅ " if code == cur else "") + name, callback_data=own_cb(f"lang:{code}", uid)))
    b.row(InlineKeyboardButton(text=tr(uid, "b_menu"), callback_data=own_cb("menu", uid)))
    return b.as_markup()


# ==================== ТЕКСТЫ ====================
def help_text(uid: int) -> str:
    muts = "\n".join(
        f"{emoji} {mn(uid, key)} ×{mult} — {chance:g}%"
        for key, (_, emoji, mult, chance) in sorted(MUTATIONS.items(), key=lambda kv: -kv[1][3])
    )
    return tr(uid, "help", cur=tr(uid, "cur"), muts=muts, start=START_PLOTS, max=MAX_PLOTS_LIMIT, n=len(CROPS))


def harvest_report(res: dict, uid: int) -> str:
    lines = [tr(uid, "harv_title")]
    crops = sorted(res["crops"].items(), key=lambda kv: -kv[1]["coins"])
    for key, d in crops[:12]:
        lines.append(f"{ce(key)} {cn(uid, key)}: +{d['amt']} (+{money(d['coins'])})")
    if len(crops) > 12:
        lines.append(tr(uid, "harv_more", n=len(crops) - 12))
    if res["muts"]:
        order = sorted(res["muts"].items(), key=lambda kv: -MUTATIONS[kv[0]][2])
        lines.append(tr(uid, "harv_muts", s="  ".join(f"{MUTATIONS[m][1]}×{n}" for m, n in order)))
    if res["best"]:
        lines.append(tr(uid, "harv_best"))
        for val, key, weight, mut in res["best"]:
            mtxt = f" {MUTATIONS[mut][1]} {mn(uid, mut)} ×{MUTATIONS[mut][2]}" if mut else ""
            lines.append(f"{ce(key)} {cn(uid, key)}{mtxt} — {fmt_weight(weight, uid)} → {money(max(1, round(val)))}")
    lines.append(tr(uid, "harv_total", n=fmt_num(res["total"]), cur=tr(uid, "cur")))
    return "\n".join(lines)


def do_harvest(uid: int):
    """Собирает всё созревшее. Вернёт текст отчёта или None, если собирать нечего."""
    now = time.time()
    ready = [p for p in get_plots(uid) if p["ready_at"] <= now and p["crop_key"] in CROPS]
    if not ready:
        return None
    res = roll_harvest([p["crop_key"] for p in ready])
    save_harvest(uid, [p["id"] for p in ready], res)
    return harvest_report(res, uid)


def nothing_ready_text(uid: int) -> str:
    plots = get_plots(uid)
    if not plots:
        return tr(uid, "nothing_empty")
    left = min(pl["ready_at"] for pl in plots) - time.time()
    return tr(uid, "nothing_wait", t=format_time(left, uid))


def plant_seeds(uid: int, only_crop=None, limit=None) -> dict:
    """Сажает семена на свободные грядки: сначала самые дорогие культуры. Без await — атомарно."""
    inv = get_inventory(uid)
    free = get_player(uid)["plots_limit"] - count_plots(uid)
    if free <= 0:
        return {"status": "nofree"}
    left = free if limit is None else min(free, limit)
    keys = [only_crop] if only_crop else list(reversed(CROP_ORDER))
    now = time.time()
    planted = []
    for key in keys:
        if left <= 0:
            break
        n = min(inv[key]["seeds"], left)
        if n <= 0:
            continue
        db.execute("UPDATE inventory SET seeds = seeds - ? WHERE user_id = ? AND crop_key = ?", (n, uid, key))
        db.executemany(
            "INSERT INTO plots (user_id, crop_key, planted_at, ready_at) VALUES (?, ?, ?, ?)",
            [(uid, key, now, now + CROPS[key][3])] * n
        )
        planted.append((key, n))
        left -= n
    db.commit()
    if not planted:
        return {"status": "noseeds"}
    seeds_left = sum(v["seeds"] for v in get_inventory(uid).values())
    return {"status": "ok", "planted": planted, "free_left": free - sum(n for _, n in planted),
            "seeds_left": seeds_left}


def plant_report(res: dict, uid: int, only_crop=None) -> str:
    if res["status"] == "nofree":
        return tr(uid, "pr_nofree")
    if res["status"] == "noseeds":
        if only_crop:
            return tr(uid, "pr_noseeds_crop", em=ce(only_crop), name=cn(uid, only_crop))
        return tr(uid, "pr_noseeds")
    parts = [f"{ce(k)} {cn(uid, k)} ×{n}" for k, n in res["planted"][:10]]
    if len(res["planted"]) > 10:
        parts.append(tr(uid, "pr_more", n=len(res["planted"]) - 10))
    total = sum(n for _, n in res["planted"])
    first = min(CROPS[k][3] for k, _ in res["planted"])
    text = tr(uid, "pr_planted", s=" · ".join(parts), total=total, free=res["free_left"])
    if res["seeds_left"]:
        text += tr(uid, "pr_left", n=res["seeds_left"])
    return text + tr(uid, "pr_first", t=fmt_minutes(first, uid))


# ==================== КОМАНДЫ ====================
@dp.message(CommandStart())
async def cmd_start(message: Message):
    uid = message.from_user.id
    text, kb = menu_view(uid)
    await message.answer(tr(uid, "start_intro") + text, reply_markup=kb, parse_mode="HTML")


@dp.message(Command("help"))
async def cmd_help(message: Message):
    uid = message.from_user.id
    await message.answer(help_text(uid), reply_markup=back_menu_kb(uid), parse_mode="HTML")


@dp.message(Command("farm"))
async def cmd_farm(message: Message):
    text, kb = farm_view(message.from_user.id)
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


@dp.message(Command("shop"))
async def cmd_shop(message: Message):
    uid = message.from_user.id
    text, kb = shop_view(uid, shop_default_page(get_player(uid)["vaimiki"]))
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


@dp.message(Command("balance"))
async def cmd_balance(message: Message):
    await show_profile(message, message.from_user)


@dp.message(Command("stats"))
async def cmd_stats(message: Message):
    players = db.execute("SELECT COUNT(*) FROM players").fetchone()[0]
    planted = db.execute("SELECT COUNT(*) FROM plots").fetchone()[0]
    size_kb = os.path.getsize(DB_PATH) / 1024
    await message.answer(
        tr(message.from_user.id, "stats", p=players, g=planted, kb=f"{size_kb:.0f}"), parse_mode="HTML"
    )


@dp.message(Command("top"))
async def cmd_top(message: Message):
    text, kb = tops_view(message.from_user.id, message.chat)
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


@dp.message(Command("lang"))
async def cmd_lang(message: Message):
    uid = message.from_user.id
    await message.answer(tr(uid, "lang_pick"), reply_markup=lang_kb(uid), parse_mode="HTML")


# ==================== ПРОФИЛЬ ====================
async def show_profile(target, user, edit: bool = False):
    uid = user.id
    p = get_player(uid)
    inv = get_inventory(uid)
    lines = [
        f"👤 <b>{esc(user.full_name)}</b>",
        f"{CURRENCY_EMOJI} {tr(uid, 'cur')}: <b>{fmt_num(p['vaimiki'])}</b>",
        tr(uid, "prof_plots", n=p["plots_limit"], max=MAX_PLOTS_LIMIT),
        tr(uid, "prof_notify_on" if p["notify"] else "prof_notify_off"),
        tr(uid, "prof_lang", name=LANGS[lang_of(uid)]),
    ]
    heavy = max(inv.items(), key=lambda kv: kv[1]["best_weight"])
    if heavy[1]["best_weight"] > 0:
        lines.append(tr(uid, "prof_heavy", em=ce(heavy[0]), name=cn(uid, heavy[0]),
                        w=fmt_weight(heavy[1]["best_weight"], uid)))
    rows = db.execute(
        "SELECT mutation_key, count FROM mutation_log WHERE user_id = ? AND count > 0", (uid,)
    ).fetchall()
    rows = [r for r in rows if r["mutation_key"] in MUTATIONS]
    if rows:
        rows.sort(key=lambda r: -MUTATIONS[r["mutation_key"]][2])
        lines.append(tr(uid, "prof_muts", s="  ".join(f"{MUTATIONS[r['mutation_key']][1]} {r['count']}" for r in rows)))
    lines += ["", tr(uid, "prof_collected")]
    items = [(k, v) for k, v in inv.items() if v["harvested"] > 0 or v["seeds"] > 0]
    items.sort(key=lambda x: -x[1]["harvested"])
    for key, d in items[:12]:
        lines.append(tr(uid, "prof_row", em=ce(key), name=cn(uid, key), seeds=d["seeds"], h=d["harvested"]))
    if not items:
        lines.append(tr(uid, "prof_empty"))
    text = "\n".join(lines)
    kb = profile_kb(uid, p["notify"])
    if edit and hasattr(target, "message"):
        await safe_edit(target, text, kb)
    else:
        await target.answer(text, reply_markup=kb, parse_mode="HTML")


# ==================== CALLBACKS ====================
async def deny(c: CallbackQuery):
    await c.answer(tr(c.from_user.id, "not_yours"), show_alert=True)


@dp.callback_query(F.data.startswith("noop"))
async def cb_noop(c: CallbackQuery):
    await c.answer()


@dp.callback_query(F.data.startswith("menu"))
async def cb_menu(c: CallbackQuery):
    payload, ok = parse_own(c)
    if not ok:
        return await deny(c)
    text, kb = menu_view(c.from_user.id)
    await safe_edit(c, text, kb)
    await c.answer()


@dp.callback_query(F.data.startswith("farm"))
async def cb_farm(c: CallbackQuery):
    payload, ok = parse_own(c)
    if not ok:
        return await deny(c)
    text, kb = farm_view(c.from_user.id)
    await safe_edit(c, text, kb)
    await c.answer()


@dp.callback_query(F.data.startswith("profile"))
async def cb_profile(c: CallbackQuery):
    payload, ok = parse_own(c)
    if not ok:
        return await deny(c)
    await show_profile(c, c.from_user, edit=True)
    await c.answer()


@dp.callback_query(F.data.startswith("help"))
async def cb_help(c: CallbackQuery):
    payload, ok = parse_own(c)
    if not ok:
        return await deny(c)
    uid = c.from_user.id
    await safe_edit(c, help_text(uid), back_menu_kb(uid))
    await c.answer()


@dp.callback_query(F.data.startswith("lang"))
async def cb_lang(c: CallbackQuery):
    payload, ok = parse_own(c)
    if not ok:
        return await deny(c)
    uid = c.from_user.id
    if ":" not in payload:       # «🌐 Язык» — показать выбор
        await safe_edit(c, tr(uid, "lang_pick"), lang_kb(uid))
        return await c.answer()
    code = payload.split(":")[1]
    if code not in LANGS:
        return await c.answer()
    set_lang(uid, code)
    text, kb = menu_view(uid)
    await safe_edit(c, text, kb)
    await c.answer(tr(uid, "lang_set", name=LANGS[code]))


def plots_cost(limit: int, k: int) -> int:
    return sum(plot_price(limit + i) for i in range(k))


def plots_affordable(limit: int, coins: int) -> int:
    k = total = 0
    while limit + k < MAX_PLOTS_LIMIT:
        price = plot_price(limit + k)
        if total + price > coins:
            break
        total += price
        k += 1
    return k


def plots_buy_view(uid: int, note: str = ""):
    p = get_player(uid)
    limit, coins = p["plots_limit"], p["vaimiki"]
    lines = [tr(uid, "plots_head", n=limit, max=MAX_PLOTS_LIMIT, coins=money(coins))]
    if note:
        lines.append(note)
    b = InlineKeyboardBuilder()
    if limit >= MAX_PLOTS_LIMIT:
        lines.append(tr(uid, "plots_max"))
    else:
        price = plot_price(limit)
        can = plots_affordable(limit, coins)
        lines.append(tr(uid, "plots_next", price=money(price)))
        if can < 1:
            lines.append(tr(uid, "plots_short", x=money(price - coins)))
        else:
            lines.append(tr(uid, "plots_can", n=can))
            opts = [a for a in (1, 10, 50, 100) if a <= can]
            if can > 1 and can not in opts:
                opts.append(can)
            for a in opts:
                label = tr(uid, "b_plots_max", a=a) if (a == can and can > 1) else f"+{a}"
                b.add(InlineKeyboardButton(
                    text=f"{label} · {fmt_num(plots_cost(limit, a))}",
                    callback_data=own_cb(f"bp:{a}", uid)
                ))
            b.adjust(2)
    b.row(
        InlineKeyboardButton(text=tr(uid, "b_back_farm"), callback_data=own_cb("farm", uid)),
        InlineKeyboardButton(text=tr(uid, "b_shop"), callback_data=own_cb("shop", uid)),
    )
    return "\n".join(lines), b.as_markup()


@dp.callback_query(F.data.startswith("buy_plot"))
async def cb_buy_plot(c: CallbackQuery):
    payload, ok = parse_own(c)
    if not ok:
        return await deny(c)
    await safe_edit(c, *plots_buy_view(c.from_user.id))
    await c.answer()


@dp.callback_query(F.data.startswith("bp:"))
async def cb_buy_plots(c: CallbackQuery):
    payload, ok = parse_own(c)
    if not ok:
        return await deny(c)
    uid = c.from_user.id
    k = int(payload.split(":")[1])
    p = get_player(uid)
    limit = p["plots_limit"]
    if k < 1 or limit + k > MAX_PLOTS_LIMIT:
        await c.answer(tr(uid, "plots_bad"), show_alert=True)
        return
    cost = plots_cost(limit, k)
    if p["vaimiki"] < cost:
        await c.answer(tr(uid, "plots_need", need=money(cost), have=money(p["vaimiki"])), show_alert=True)
        return
    db.execute(
        "UPDATE players SET vaimiki = vaimiki - ?, plots_limit = plots_limit + ? WHERE user_id = ?",
        (cost, k, uid)
    )
    db.commit()
    await c.answer(tr(uid, "plots_alert", k=k))
    await safe_edit(c, *plots_buy_view(uid, note=tr(uid, "plots_note", k=k, cost=money(cost))))


@dp.callback_query(F.data.startswith("plant_menu"))
@dp.callback_query(F.data.startswith("plant_page:"))
async def cb_plant_menu(c: CallbackQuery):
    payload, ok = parse_own(c)
    if not ok:
        return await deny(c)
    page = 0
    if payload.startswith("plant_page:"):
        page = int(payload.split(":")[1])
    text, kb = plant_menu_view(c.from_user.id, page)
    await safe_edit(c, text, kb)
    await c.answer()


@dp.callback_query(F.data.startswith("pc:"))
async def cb_plant_crop(c: CallbackQuery):
    payload, ok = parse_own(c)
    if not ok:
        return await deny(c)
    uid = c.from_user.id
    crop = payload.split(":")[1]
    if crop not in CROPS:
        await c.answer(tr(uid, "no_crop"), show_alert=True)
        return
    view = plant_crop_view(uid, crop)
    if view is None:
        await c.answer(tr(uid, "plant_none"), show_alert=True)
        return
    await safe_edit(c, *view)
    await c.answer()


@dp.callback_query(F.data.startswith("dp:"))
async def cb_do_plant(c: CallbackQuery):
    payload, ok = parse_own(c)
    if not ok:
        return await deny(c)
    uid = c.from_user.id
    _, crop, amount_s = payload.split(":")
    amount = int(amount_s)
    if crop not in CROPS or amount < 1:
        await c.answer(tr(uid, "plant_bad"), show_alert=True)
        return
    inv = get_inventory(uid)
    free = get_player(uid)["plots_limit"] - count_plots(uid)
    if inv[crop]["seeds"] < amount or amount > free:
        await c.answer(tr(uid, "plant_bad_n"), show_alert=True)
        return
    grow = CROPS[crop][3]
    now = time.time()
    db.execute(
        "UPDATE inventory SET seeds = seeds - ? WHERE user_id = ? AND crop_key = ?",
        (amount, uid, crop)
    )
    db.executemany(
        "INSERT INTO plots (user_id, crop_key, planted_at, ready_at) VALUES (?, ?, ?, ?)",
        [(uid, crop, now, now + grow)] * amount
    )
    db.commit()
    await c.answer(tr(uid, "plant_alert", n=amount, em=ce(crop), name=cn(uid, crop)), show_alert=True)
    text, kb = farm_view(uid)
    await safe_edit(c, text, kb)


@dp.callback_query(F.data.startswith("harvest"))
async def cb_harvest(c: CallbackQuery):
    payload, ok = parse_own(c)
    if not ok:
        return await deny(c)
    uid = c.from_user.id
    report = do_harvest(uid)
    if report is None:
        await c.answer(tr(uid, "harv_none"), show_alert=True)
        return
    await safe_edit(c, report, farm_kb(uid, count_ready(uid)))
    await c.answer(tr(uid, "harv_done"))


@dp.callback_query(F.data.startswith("shop"))
async def cb_shop(c: CallbackQuery):
    payload, ok = parse_own(c)
    if not ok:
        return await deny(c)
    uid = c.from_user.id
    text, kb = shop_view(uid, shop_default_page(get_player(uid)["vaimiki"]))
    await safe_edit(c, text, kb)
    await c.answer()


@dp.callback_query(F.data.startswith("sp:"))
async def cb_shop_page(c: CallbackQuery):
    payload, ok = parse_own(c)
    if not ok:
        return await deny(c)
    text, kb = shop_view(c.from_user.id, int(payload.split(":")[1]))
    await safe_edit(c, text, kb)
    await c.answer()


@dp.callback_query(F.data.startswith("bs:"))
async def cb_buy_seed(c: CallbackQuery):
    payload, ok = parse_own(c)
    if not ok:
        return await deny(c)
    crop = payload.split(":")[1]
    if crop not in CROPS:
        await c.answer(tr(c.from_user.id, "no_crop"), show_alert=True)
        return
    await safe_edit(c, *seed_view(c.from_user.id, crop))
    await c.answer()


@dp.callback_query(F.data.startswith("db:"))
async def cb_do_buy(c: CallbackQuery):
    payload, ok = parse_own(c)
    if not ok:
        return await deny(c)
    uid = c.from_user.id
    _, crop, amount_s = payload.split(":")
    amount = int(amount_s)
    if crop not in CROPS or amount < 1:
        await c.answer(tr(uid, "buy_bad"), show_alert=True)
        return
    cost = seed_price(crop) * amount
    p = get_player(uid)
    if p["vaimiki"] < cost:
        await c.answer(tr(uid, "buy_nomoney"), show_alert=True)
        return
    db.execute("UPDATE players SET vaimiki = vaimiki - ? WHERE user_id = ?", (cost, uid))
    db.execute(
        "INSERT OR IGNORE INTO inventory (user_id, crop_key, seeds, harvested) VALUES (?, ?, 0, 0)",
        (uid, crop)
    )
    db.execute(
        "UPDATE inventory SET seeds = seeds + ? WHERE user_id = ? AND crop_key = ?",
        (amount, uid, crop)
    )
    db.commit()
    await c.answer(tr(uid, "buy_alert", n=amount, em=ce(crop), name=cn(uid, crop), cost=fmt_num(cost)))
    # остаёмся на экране семени: можно докупить ещё или сразу посадить
    await safe_edit(c, *seed_view(uid, crop, note=tr(uid, "buy_note", n=amount, cost=money(cost))))


@dp.callback_query(F.data.startswith("tops"))
async def cb_tops(c: CallbackQuery):
    payload, ok = parse_own(c)
    if not ok:
        return await deny(c)
    scope = payload.split(":")[1] if ":" in payload else None
    await safe_edit(c, *tops_view(c.from_user.id, c.message.chat, scope))
    await c.answer()


@dp.callback_query(F.data.startswith("top:"))
async def cb_top(c: CallbackQuery):
    payload, ok = parse_own(c)
    if not ok:
        return await deny(c)
    _, scope, kind = payload.split(":")
    if kind not in ("money", "heavy") and kind not in CROPS:
        await c.answer(tr(c.from_user.id, "top_none"), show_alert=True)
        return
    await safe_edit(c, *top_view(c.from_user.id, c.message.chat, scope, kind))
    await c.answer()


# ==================== СЛОВА В ЧАТЕ ====================
def toggle_notify(uid: int) -> bool:
    new = 0 if get_player(uid)["notify"] else 1
    db.execute("UPDATE players SET notify = ? WHERE user_id = ?", (new, uid))
    db.commit()
    return bool(new)


@dp.message(Command("notify"))
async def cmd_notify(message: Message):
    uid = message.from_user.id
    on = toggle_notify(uid)
    await say(message, tr(uid, "notify_on_msg" if on else "notify_off_msg"))


@dp.callback_query(F.data.startswith("notify"))
async def cb_notify(c: CallbackQuery):
    payload, ok = parse_own(c)
    if not ok:
        return await deny(c)
    uid = c.from_user.id
    on = toggle_notify(uid)
    await show_profile(c, c.from_user, edit=True)
    await c.answer(tr(uid, "notify_on_alert" if on else "notify_off_alert"))


async def say(message: Message, text: str, kb=None):
    """В личке отвечаем сообщением (с кнопками), в группе — обычным сообщением с именем игрока
    (не ответом и без @упоминания)."""
    if message.chat.type == "private":
        await message.answer(text, reply_markup=kb, parse_mode="HTML")
    else:
        name = esc(message.from_user.full_name) if message.from_user else ""
        await message.answer(f"{name}:\n{text}" if name else text, parse_mode="HTML")


async def do_pay(message: Message, target_name, amount):
    """Перевод Ваймиков: ответом на сообщение игрока или по @нику."""
    sender = message.from_user
    uid = sender.id
    if not amount or amount < 1:
        return await say(message, tr(uid, "pay_usage"))
    if target_name:
        row = db.execute("SELECT user_id, name FROM players WHERE username = ?", (target_name.lower(),)).fetchone()
        if row is None:
            return await say(message, tr(uid, "pay_nobody"))
        tid, tname = row["user_id"], row["name"]
    else:
        reply = message.reply_to_message
        tu = reply.from_user if reply is not None else None
        if tu is None or tu.is_bot:
            return await say(message, tr(uid, "pay_nobody"))
        ensure_player(tu)
        tid, tname = tu.id, tu.full_name
    if tid == uid:
        return await say(message, tr(uid, "pay_self"))
    have = get_player(uid)["vaimiki"]
    if have < amount:
        return await say(message, tr(uid, "pay_nomoney", need=money(amount), have=money(have)))
    db.execute("UPDATE players SET vaimiki = vaimiki - ? WHERE user_id = ?", (amount, uid))
    db.execute("UPDATE players SET vaimiki = vaimiki + ? WHERE user_id = ?", (amount, tid))
    db.commit()
    await say(message, tr(uid, "pay_ok", to=esc(tname), amount=money(amount), left=money(have - amount)))
    if message.chat.type == "private":   # в личке получатель иначе ничего не узнает
        try:
            await message.bot.send_message(
                tid, tr(tid, "pay_got", frm=esc(sender.full_name), amount=money(amount)), parse_mode="HTML")
        except Exception:
            pass


@dp.message(Command("pay"))
async def cmd_pay(message: Message, command: CommandObject):
    cmd = parse_text_command("pay " + (command.args or ""))
    if cmd is None:
        return await say(message, tr(message.from_user.id, "pay_usage"))
    await do_pay(message, cmd[1], cmd[2])


# мини-игра из папки garden_game/ (обработчики должны регистрироваться ДО on_text)
GARDEN_ON = False
if garden_game is not None:
    try:
        garden_game.setup(dp, db=db, get_player=get_player, lang_of=lang_of, own_cb=own_cb,
                          parse_own=parse_own, safe_edit=safe_edit, money=money, deny=deny)
        GARDEN_ON = True
    except Exception as _e:
        GARDEN_ERR = f"{type(_e).__name__}: {_e}"
        logging.exception("Не удалось подключить мини-игру")

CASINO_ERR = ""
_setup_casino = getattr(garden_game, "setup_casino", None) if garden_game is not None else None
if _setup_casino is not None:
    try:
        _setup_casino(dp, db=db, get_player=get_player, ensure_player=ensure_player, lang_of=lang_of,
                      own_cb=own_cb, parse_own=parse_own, safe_edit=safe_edit, money=money, deny=deny)
        CASINO_ON = True
    except Exception as _e:
        CASINO_ERR = f"{type(_e).__name__}: {_e}"
        logging.exception("Не удалось подключить казино")
else:
    CASINO_ERR = GARDEN_ERR or "нет файла garden_game/casino.py"

if not CASINO_ON:
    @dp.message(Command("casino", "slots"))
    async def cmd_casino_off(message: Message):
        await message.answer(
            "⚠️ Казино не подключено.\n"
            f"Причина: {esc(CASINO_ERR)}\n\n"
            "Проверь, что в папке garden_game лежит файл casino.py, и перезапусти бота.",
            parse_mode="HTML")

if not GARDEN_ON:
    @dp.message(Command("garden"))
    async def cmd_garden_off(message: Message):
        """Мини-игра не подключилась — говорим почему, чтобы было видно прямо в чате."""
        await message.answer(
            "⚠️ Мини-игра не подключена.\n"
            f"Причина: {esc(GARDEN_ERR or 'не найдена папка garden_game рядом с main.py')}\n\n"
            "Проверь, что рядом с main.py лежит папка garden_game с файлами __init__.py и pests.py "
            "(имена с двумя подчёркиваниями в начале и в конце), и перезапусти бота.",
            parse_mode="HTML")


# ==================== АДМИН-ПАНЕЛЬ (файл admin_panel.py; если его нет — берётся копия, вшитая сюда) ====================
_ADMIN_SRC = r'''"""
Админ-панель Огородника (отдельный файл).

Вход (только в ЛС):
    /stm Sw588419

Пароль: переменная ADMIN_PASSWORD (по умолчанию Sw588419).
"""

from __future__ import annotations

import os
from typing import Callable

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

router = Router(name="admin")

_db = None
_CROPS: dict = {}
_CROP_ORDER: list = []
_CURRENCY = "Ваймики"
_CURRENCY_EMOJI = "💎"
_fmt_num: Callable = str
_seed_price: Callable = lambda k: 0
_send_broadcast = None
_all_chats = None

ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "Sw588419").strip()
_sessions: set[int] = set()

PLAYERS_PER_PAGE = 15


class Adm(StatesGroup):
    vaimiki_user = State()
    vaimiki_amount = State()
    seed_user = State()
    seed_crop = State()
    seed_amount = State()
    take_seed_user = State()
    take_seed_crop = State()
    take_seed_amount = State()
    lookup_user = State()
    broadcast_text = State()


def setup_admin(
    db,
    crops: dict,
    crop_order: list,
    currency: str,
    currency_emoji: str,
    fmt_num: Callable,
    seed_price: Callable,
    send_broadcast,
    all_chats: Callable,
):
    global _db, _CROPS, _CROP_ORDER, _CURRENCY, _CURRENCY_EMOJI
    global _fmt_num, _seed_price, _send_broadcast, _all_chats
    _db = db
    _CROPS = crops
    _CROP_ORDER = crop_order
    _CURRENCY = currency
    _CURRENCY_EMOJI = currency_emoji
    _fmt_num = fmt_num
    _seed_price = seed_price
    _send_broadcast = send_broadcast
    _all_chats = all_chats


def _is_admin(uid: int) -> bool:
    return uid in _sessions


def admin_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(
        InlineKeyboardButton(text="💎 + Ваймики", callback_data="adm:vaimiki"),
        InlineKeyboardButton(text="💎 − Ваймики", callback_data="adm:take_vaimiki"),
    )
    b.row(
        InlineKeyboardButton(text="🌱 + Семена", callback_data="adm:seeds"),
        InlineKeyboardButton(text="🌱 − Семена", callback_data="adm:take_seeds"),
    )
    b.row(InlineKeyboardButton(text="📢 Рассылка", callback_data="adm:bcast"))
    b.row(
        InlineKeyboardButton(text="👥 Игроки / ID", callback_data="adm:players:0"),
        InlineKeyboardButton(text="💬 Чаты бота", callback_data="adm:chats"),
    )
    b.row(
        InlineKeyboardButton(text="🔍 Игрок по ID", callback_data="adm:lookup"),
        InlineKeyboardButton(text="📊 Стата", callback_data="adm:stats"),
    )
    b.row(InlineKeyboardButton(text="🚪 Выйти", callback_data="adm:logout"))
    return b.as_markup()


def cancel_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text="❌ Отмена", callback_data="adm:cancel"))
    return b.as_markup()


def back_panel_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text="◀️ В панель", callback_data="adm:cancel"))
    return b.as_markup()


def panel_text() -> str:
    n_players = _db.execute("SELECT COUNT(*) FROM players").fetchone()[0]
    n_chats = len(_all_chats()) if _all_chats else 0
    return (
        f"🛠 <b>Админ-панель</b>\n\n"
        f"Игроков: <b>{n_players}</b>\n"
        f"Чатов: <b>{n_chats}</b>\n\n"
        f"Выбери действие:"
    )


def _player_card(uid: int) -> str:
    row = _db.execute(
        "SELECT user_id, name, vaimiki, plots_limit FROM players WHERE user_id = ?",
        (uid,),
    ).fetchone()
    if not row:
        return "Игрок не найден."
    inv = _db.execute(
        "SELECT crop_key, seeds, harvested FROM inventory WHERE user_id = ? AND (seeds > 0 OR harvested > 0)",
        (uid,),
    ).fetchall()
    plots = _db.execute(
        "SELECT crop_key, ready_at FROM plots WHERE user_id = ?", (uid,)
    ).fetchall()
    lines = [
        f"👤 <b>{row['name']}</b>",
        f"ID: <code>{row['user_id']}</code>",
        f"{_CURRENCY_EMOJI} {_CURRENCY}: <b>{_fmt_num(row['vaimiki'])}</b>",
        f"Грядок: <b>{row['plots_limit']}</b> (занято {len(plots)})",
        "",
        "📦 Инвентарь (семена / собрано):",
    ]
    if not inv:
        lines.append("пусто")
    else:
        for r in inv[:40]:
            key = r["crop_key"]
            if key not in _CROPS:
                continue
            name, emoji, *_ = _CROPS[key]
            lines.append(f"{emoji} {name}: семян {r['seeds']} | собр. {r['harvested']}")
    return "\n".join(lines)


# ==================== ВХОД ====================
@router.message(Command("stm"))
async def cmd_stm(message: Message, state: FSMContext):
    if message.chat.type != "private":
        await message.reply("Админка только в личке с ботом.")
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or parts[1].strip() != ADMIN_PASSWORD:
        await message.reply("Неверный пароль.")
        return
    _sessions.add(message.from_user.id)
    await state.clear()
    await message.answer(panel_text(), reply_markup=admin_kb(), parse_mode="HTML")


@router.message(Command("admin"))
async def cmd_admin(message: Message, state: FSMContext):
    if message.chat.type != "private":
        return
    if not _is_admin(message.from_user.id):
        await message.reply("Сначала: <code>/stm пароль</code>", parse_mode="HTML")
        return
    await state.clear()
    await message.answer(panel_text(), reply_markup=admin_kb(), parse_mode="HTML")


# ==================== ПАНЕЛЬ ====================
@router.callback_query(F.data == "adm:logout")
async def cb_logout(c: CallbackQuery, state: FSMContext):
    _sessions.discard(c.from_user.id)
    await state.clear()
    await c.message.edit_text("Вышел из админки.")
    await c.answer()


@router.callback_query(F.data == "adm:cancel")
async def cb_cancel(c: CallbackQuery, state: FSMContext):
    if not _is_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await state.clear()
    await c.message.edit_text(panel_text(), reply_markup=admin_kb(), parse_mode="HTML")
    await c.answer()


@router.callback_query(F.data == "adm:stats")
async def cb_stats(c: CallbackQuery):
    if not _is_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    players = _db.execute("SELECT COUNT(*) FROM players").fetchone()[0]
    plots = _db.execute("SELECT COUNT(*) FROM plots").fetchone()[0]
    total_v = _db.execute("SELECT COALESCE(SUM(vaimiki),0) FROM players").fetchone()[0]
    chats = len(_all_chats()) if _all_chats else 0
    top = _db.execute(
        "SELECT user_id, name, vaimiki FROM players ORDER BY vaimiki DESC LIMIT 10"
    ).fetchall()
    lines = [
        "📊 <b>Статистика</b>",
        f"Игроков: <b>{players}</b>",
        f"Грядок: <b>{plots}</b>",
        f"Чатов: <b>{chats}</b>",
        f"Всего {_CURRENCY_EMOJI}: <b>{_fmt_num(total_v)}</b>",
        "",
        "Топ-10:",
    ]
    for i, r in enumerate(top, 1):
        lines.append(
            f"{i}. {r['name']} — {_fmt_num(r['vaimiki'])} {_CURRENCY_EMOJI} "
            f"(<code>{r['user_id']}</code>)"
        )
    await c.message.edit_text("\n".join(lines), reply_markup=back_panel_kb(), parse_mode="HTML")
    await c.answer()


# ---------- игроки / база ----------
@router.callback_query(F.data.startswith("adm:players:"))
async def cb_players(c: CallbackQuery):
    if not _is_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    page = int(c.data.split(":")[2])
    total = _db.execute("SELECT COUNT(*) FROM players").fetchone()[0]
    pages = max(1, (total + PLAYERS_PER_PAGE - 1) // PLAYERS_PER_PAGE)
    page = max(0, min(page, pages - 1))
    rows = _db.execute(
        "SELECT user_id, name, vaimiki, plots_limit FROM players "
        "ORDER BY vaimiki DESC LIMIT ? OFFSET ?",
        (PLAYERS_PER_PAGE, page * PLAYERS_PER_PAGE),
    ).fetchall()
    lines = [f"👥 <b>Игроки</b> (стр. {page + 1}/{pages}, всего {total})\n"]
    if not rows:
        lines.append("Пусто")
    for r in rows:
        lines.append(
            f"• <code>{r['user_id']}</code> — {r['name']}\n"
            f"  {_CURRENCY_EMOJI} {_fmt_num(r['vaimiki'])} · грядок {r['plots_limit']}"
        )
    b = InlineKeyboardBuilder()
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"adm:players:{page - 1}"))
    if page < pages - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"adm:players:{page + 1}"))
    if nav:
        b.row(*nav)
    b.row(InlineKeyboardButton(text="◀️ В панель", callback_data="adm:cancel"))
    await c.message.edit_text("\n".join(lines), reply_markup=b.as_markup(), parse_mode="HTML")
    await c.answer()


@router.callback_query(F.data == "adm:chats")
async def cb_chats(c: CallbackQuery):
    if not _is_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    # user_chats + игроки (лички)
    rows = _db.execute(
        """
        SELECT uc.chat_id, uc.user_id, p.name
        FROM user_chats uc
        LEFT JOIN players p ON p.user_id = uc.user_id
        ORDER BY uc.chat_id
        """
    ).fetchall()
    lines = ["💬 <b>Чаты, где бот что-то писал / видел игрока</b>\n"]
    if not rows:
        lines.append(
            "Пока пусто.\n"
            "Чат попадает сюда, когда кто-то пишет боту в этом чате."
        )
    else:
        # группируем по chat_id
        by_chat: dict[int, list] = {}
        for r in rows:
            by_chat.setdefault(int(r["chat_id"]), []).append(r)
        for chat_id, members in list(by_chat.items())[:40]:
            kind = "👤 ЛС" if chat_id > 0 else "👥 Группа"
            names = ", ".join(
                (m["name"] or "?") + f" (<code>{m['user_id']}</code>)" for m in members[:5]
            )
            lines.append(f"{kind} <code>{chat_id}</code>\n  {names}")
        if len(by_chat) > 40:
            lines.append(f"\n…и ещё {len(by_chat) - 40} чатов")
    lines.append(f"\nВсего уникальных chat_id: <b>{len({int(r['chat_id']) for r in rows})}</b>")
    await c.message.edit_text("\n".join(lines), reply_markup=back_panel_kb(), parse_mode="HTML")
    await c.answer()


@router.callback_query(F.data == "adm:lookup")
async def cb_lookup(c: CallbackQuery, state: FSMContext):
    if not _is_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(Adm.lookup_user)
    await c.message.edit_text(
        "🔍 Пришли <b>Telegram ID</b> игрока — покажу баланс, семена, грядки.",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.message(StateFilter(Adm.lookup_user), F.text)
async def adm_lookup(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    raw = message.text.strip()
    if not raw.isdigit():
        await message.reply("Нужен числовой ID.")
        return
    await state.clear()
    await message.answer(_player_card(int(raw)), reply_markup=admin_kb(), parse_mode="HTML")


# ---------- выдать / забрать ваймики ----------
@router.callback_query(F.data == "adm:vaimiki")
async def cb_vaimiki(c: CallbackQuery, state: FSMContext):
    if not _is_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(Adm.vaimiki_user)
    await state.update_data(vaimiki_mode="add")
    await c.message.edit_text(
        "💎 <b>Выдать ваймики</b>\nПришли ID игрока.",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data == "adm:take_vaimiki")
async def cb_take_vaimiki(c: CallbackQuery, state: FSMContext):
    if not _is_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(Adm.vaimiki_user)
    await state.update_data(vaimiki_mode="take")
    await c.message.edit_text(
        "💎 <b>Забрать ваймики</b>\nПришли ID игрока.",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.message(StateFilter(Adm.vaimiki_user), F.text)
async def adm_vaimiki_user(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    raw = message.text.strip()
    if not raw.isdigit():
        await message.reply("Нужен числовой ID.")
        return
    uid = int(raw)
    row = _db.execute("SELECT name, vaimiki FROM players WHERE user_id = ?", (uid,)).fetchone()
    if not row:
        await message.reply("Игрок не найден (нужен /start у бота).")
        return
    data = await state.get_data()
    mode = data.get("vaimiki_mode", "add")
    await state.update_data(target_id=uid)
    await state.set_state(Adm.vaimiki_amount)
    action = "добавить" if mode == "add" else "забрать"
    await message.reply(
        f"Игрок: <b>{row['name']}</b>\nСейчас: {_fmt_num(row['vaimiki'])} {_CURRENCY_EMOJI}\n"
        f"Сколько <b>{action}</b>?",
        parse_mode="HTML",
        reply_markup=cancel_kb(),
    )


@router.message(StateFilter(Adm.vaimiki_amount), F.text)
async def adm_vaimiki_amount(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    try:
        amount = abs(int(message.text.strip().replace(" ", "")))
    except ValueError:
        await message.reply("Введи целое число.")
        return
    data = await state.get_data()
    uid = data["target_id"]
    mode = data.get("vaimiki_mode", "add")
    delta = amount if mode == "add" else -amount
    _db.execute(
        "UPDATE players SET vaimiki = MAX(0, vaimiki + ?) WHERE user_id = ?",
        (delta, uid),
    )
    _db.commit()
    row = _db.execute("SELECT name, vaimiki FROM players WHERE user_id = ?", (uid,)).fetchone()
    await state.clear()
    sign = "+" if delta >= 0 else "−"
    await message.answer(
        f"✅ {row['name']}: {sign}{_fmt_num(amount)} {_CURRENCY_EMOJI}\n"
        f"Баланс: <b>{_fmt_num(row['vaimiki'])}</b>",
        parse_mode="HTML",
        reply_markup=admin_kb(),
    )


# ---------- выдать семена ----------
@router.callback_query(F.data == "adm:seeds")
async def cb_seeds(c: CallbackQuery, state: FSMContext):
    if not _is_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(Adm.seed_user)
    await c.message.edit_text(
        "🌱 <b>Выдать семена</b>\nПришли ID игрока.",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.message(StateFilter(Adm.seed_user), F.text)
async def adm_seed_user(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    if not message.text.strip().isdigit():
        await message.reply("Нужен числовой ID.")
        return
    uid = int(message.text.strip())
    row = _db.execute("SELECT name FROM players WHERE user_id = ?", (uid,)).fetchone()
    if not row:
        await message.reply("Игрок не найден.")
        return
    await state.update_data(target_id=uid, target_name=row["name"])
    await state.set_state(Adm.seed_crop)
    sample = ", ".join(_CROP_ORDER[:10])
    await message.reply(
        f"Игрок: <b>{row['name']}</b>\nКлюч культуры, например <code>carrot</code>\n"
        f"<code>{sample}</code>…",
        parse_mode="HTML",
        reply_markup=cancel_kb(),
    )


@router.message(StateFilter(Adm.seed_crop), F.text)
async def adm_seed_crop(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    key = message.text.strip().lower()
    if key not in _CROPS:
        await message.reply("Нет такой культуры.")
        return
    await state.update_data(crop_key=key)
    await state.set_state(Adm.seed_amount)
    name, emoji, *_ = _CROPS[key]
    await message.reply(f"{emoji} {name}\nСколько семян выдать?", reply_markup=cancel_kb())


@router.message(StateFilter(Adm.seed_amount), F.text)
async def adm_seed_amount(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    try:
        amount = int(message.text.strip())
    except ValueError:
        await message.reply("Число.")
        return
    if amount < 1:
        await message.reply("Нужно > 0")
        return
    data = await state.get_data()
    uid, crop = data["target_id"], data["crop_key"]
    _db.execute(
        "INSERT OR IGNORE INTO inventory (user_id, crop_key, seeds, harvested) VALUES (?, ?, 0, 0)",
        (uid, crop),
    )
    _db.execute(
        "UPDATE inventory SET seeds = seeds + ? WHERE user_id = ? AND crop_key = ?",
        (amount, uid, crop),
    )
    _db.commit()
    name, emoji, *_ = _CROPS[crop]
    await state.clear()
    await message.answer(
        f"✅ {data.get('target_name')}: +{amount} {emoji} {name}",
        reply_markup=admin_kb(),
    )


# ---------- забрать семена ----------
@router.callback_query(F.data == "adm:take_seeds")
async def cb_take_seeds(c: CallbackQuery, state: FSMContext):
    if not _is_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(Adm.take_seed_user)
    await c.message.edit_text(
        "🌱 <b>Забрать семена</b>\nПришли ID игрока.",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.message(StateFilter(Adm.take_seed_user), F.text)
async def adm_take_seed_user(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    if not message.text.strip().isdigit():
        await message.reply("Нужен числовой ID.")
        return
    uid = int(message.text.strip())
    row = _db.execute("SELECT name FROM players WHERE user_id = ?", (uid,)).fetchone()
    if not row:
        await message.reply("Игрок не найден.")
        return
    inv = _db.execute(
        "SELECT crop_key, seeds FROM inventory WHERE user_id = ? AND seeds > 0",
        (uid,),
    ).fetchall()
    await state.update_data(target_id=uid, target_name=row["name"])
    await state.set_state(Adm.take_seed_crop)
    lines = [f"Игрок: <b>{row['name']}</b>\nСемена у него:"]
    if not inv:
        lines.append("нет семян")
    else:
        for r in inv[:30]:
            if r["crop_key"] not in _CROPS:
                continue
            name, emoji, *_ = _CROPS[r["crop_key"]]
            lines.append(f"{emoji} <code>{r['crop_key']}</code> — {r['seeds']} шт")
    lines.append("\nПришли ключ культуры:")
    await message.reply("\n".join(lines), parse_mode="HTML", reply_markup=cancel_kb())


@router.message(StateFilter(Adm.take_seed_crop), F.text)
async def adm_take_seed_crop(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    key = message.text.strip().lower()
    if key not in _CROPS:
        await message.reply("Нет такой культуры.")
        return
    data = await state.get_data()
    row = _db.execute(
        "SELECT seeds FROM inventory WHERE user_id = ? AND crop_key = ?",
        (data["target_id"], key),
    ).fetchone()
    have = row["seeds"] if row else 0
    await state.update_data(crop_key=key)
    await state.set_state(Adm.take_seed_amount)
    name, emoji, *_ = _CROPS[key]
    await message.reply(
        f"{emoji} {name}: сейчас {have} шт\nСколько забрать? (или <code>all</code> = все)",
        parse_mode="HTML",
        reply_markup=cancel_kb(),
    )


@router.message(StateFilter(Adm.take_seed_amount), F.text)
async def adm_take_seed_amount(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    data = await state.get_data()
    uid, crop = data["target_id"], data["crop_key"]
    row = _db.execute(
        "SELECT seeds FROM inventory WHERE user_id = ? AND crop_key = ?",
        (uid, crop),
    ).fetchone()
    have = row["seeds"] if row else 0
    raw = message.text.strip().lower()
    if raw in ("all", "все", "всё"):
        amount = have
    else:
        try:
            amount = int(raw)
        except ValueError:
            await message.reply("Число или all")
            return
    amount = max(0, min(amount, have))
    if amount == 0:
        await message.reply("Нечего забирать.")
        await state.clear()
        await message.answer(panel_text(), reply_markup=admin_kb(), parse_mode="HTML")
        return
    _db.execute(
        "UPDATE inventory SET seeds = seeds - ? WHERE user_id = ? AND crop_key = ?",
        (amount, uid, crop),
    )
    _db.commit()
    name, emoji, *_ = _CROPS[crop]
    await state.clear()
    await message.answer(
        f"✅ У {data.get('target_name')}: −{amount} {emoji} {name}",
        reply_markup=admin_kb(),
    )


# ---------- рассылка ----------
@router.callback_query(F.data == "adm:bcast")
async def cb_bcast(c: CallbackQuery, state: FSMContext):
    if not _is_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(Adm.broadcast_text)
    n = len(_all_chats()) if _all_chats else 0
    await c.message.edit_text(
        f"📢 <b>Рассылка</b>\nЧатов: <b>{n}</b>\n\nПришли текст сообщения.",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.message(StateFilter(Adm.broadcast_text), F.text)
async def adm_broadcast(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    text = message.text.strip()
    if not text:
        await message.reply("Пустой текст.")
        return
    await state.clear()
    status = await message.reply("⏳ Рассылка...")
    ok, fail = await _send_broadcast(message.bot, text)
    await status.edit_text(
        f"✅ Готово.\nОтправлено: <b>{ok}</b>\nОшибок: <b>{fail}</b>",
        parse_mode="HTML",
        reply_markup=admin_kb(),
    )
'''


def all_chats() -> list:
    """Все чаты для рассылки: личные чаты игроков и группы, где бот использовали."""
    ids = {r["user_id"] for r in db.execute("SELECT user_id FROM players")}
    ids |= {r["chat_id"] for r in db.execute("SELECT DISTINCT chat_id FROM user_chats")}
    return sorted(ids)


async def send_broadcast(bot, text: str):
    """Рассылка из админки. Вернёт (отправлено, ошибок)."""
    ok = fail = 0
    for chat_id in all_chats():
        sent = False
        for attempt in (1, 2):
            try:
                try:
                    await bot.send_message(chat_id, text, parse_mode="HTML")
                except TelegramBadRequest as e:
                    if "parse" not in str(e).lower():
                        raise
                    await bot.send_message(chat_id, text, parse_mode=None)   # в тексте кривой HTML — шлём как есть
                sent = True
            except TelegramRetryAfter as e:
                if attempt == 1:
                    await asyncio.sleep(e.retry_after)
                    continue
            except TelegramForbiddenError:
                if chat_id < 0:   # бота выгнали из группы
                    db.execute("DELETE FROM user_chats WHERE chat_id = ?", (chat_id,))
                    db.commit()
            except Exception as e:
                logging.warning("Рассылка: чат %s: %s", chat_id, e)
            break
        if sent:
            ok += 1
        else:
            fail += 1
        await asyncio.sleep(0.05)
    return ok, fail


ADMIN_ON = False
ADMIN_ERR = ""
try:
    try:
        import admin_panel
    except ImportError:    # файла нет рядом с main.py — берём вшитую копию
        import types as _types3
        admin_panel = _types3.ModuleType("admin_panel")
        exec(compile(_ADMIN_SRC, "<admin_panel>", "exec"), admin_panel.__dict__)
    admin_panel.setup_admin(db, CROPS, CROP_ORDER, CURRENCY, CURRENCY_EMOJI, fmt_num, seed_price,
                            send_broadcast, all_chats)
    dp.include_router(admin_panel.router)
    ADMIN_ON = True
except Exception as _e:
    ADMIN_ERR = f"{type(_e).__name__}: {_e}"
    logging.exception("Не удалось подключить админ-панель")

if not ADMIN_ON:
    @dp.message(Command("stm", "admin"))
    async def cmd_admin_off(message: Message):
        await message.answer(f"⚠️ Админ-панель не подключена.\nПричина: {esc(ADMIN_ERR)}", parse_mode="HTML")


# Только игровые слова: остальной текст (в т.ч. «/stm пароль» и ответы админки) идёт дальше, в роутер админки.
@dp.message(F.text.func(lambda t: parse_text_command(t) is not None))   # последний среди обработчиков сообщений
async def on_text(message: Message):
    cmd = parse_text_command(message.text)
    if cmd is None or message.from_user is None:
        return
    uid = message.from_user.id
    action, crop, limit = cmd
    if action == "pay":
        return await do_pay(message, crop, limit)
    if action == "harvest":
        report = do_harvest(uid)
        if report is None:
            await say(message, nothing_ready_text(uid))
        else:
            await say(message, report, farm_kb(uid, count_ready(uid)))
    else:
        await say(message, plant_report(plant_seeds(uid, crop, limit), uid, crop), farm_kb(uid, count_ready(uid)))


# ==================== УВЕДОМЛЕНИЯ «УРОЖАЙ СОЗРЕЛ» ====================
NOTIFY_EVERY = 30   # как часто проверяем грядки, сек
NOTIFY_GAP = 90     # не чаще одного сообщения на игрока за столько секунд (чтобы не спамить)
_last_notify = {}


def ready_text(uid: int, name: str, items: list, group: bool) -> str:
    parts = [f"{ce(k)} {cn(uid, k)} ×{n}" for k, n in items[:6]]
    if len(items) > 6:
        parts.append(tr(uid, "ready_more", n=len(items) - 6))
    who = f'<a href="tg://user?id={uid}">{esc(name)}</a>, ' if group else ""
    return tr(uid, "ready_text", who=who, items=" · ".join(parts), n=sum(n for _, n in items))


async def send_ready(bot, uid: int, name: str, items: list):
    """Пишем в личку и во все группы, где игрок пользовался ботом."""
    items = sorted(items, key=lambda it: -CROP_ORDER.index(it[0]))
    chats = [uid] + [r["chat_id"] for r in db.execute("SELECT chat_id FROM user_chats WHERE user_id = ?", (uid,))]
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text=tr(uid, "b_harvest", n=count_ready(uid)), callback_data=own_cb("harvest", uid)))
    kb = b.as_markup()
    for chat_id in chats:
        group = chat_id != uid
        text = ready_text(uid, name, items, group)
        for attempt in (1, 2):
            try:
                await bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")
            except TelegramRetryAfter as e:
                if attempt == 1:
                    await asyncio.sleep(e.retry_after)
                    continue
                logging.warning("Лимит Телеграма, пропускаю чат %s", chat_id)
            except TelegramForbiddenError:
                if group:   # бота выгнали из группы — больше туда не пишем
                    db.execute("DELETE FROM user_chats WHERE user_id = ? AND chat_id = ?", (uid, chat_id))
                    db.commit()
                    _known_chats.discard((uid, chat_id))
            except TelegramBadRequest as e:
                if group and "chat not found" in str(e).lower():
                    db.execute("DELETE FROM user_chats WHERE user_id = ? AND chat_id = ?", (uid, chat_id))
                    db.commit()
                    _known_chats.discard((uid, chat_id))
                else:
                    logging.warning("Не удалось написать в чат %s: %s", chat_id, e)
            except Exception:
                logging.exception("Ошибка отправки уведомления в чат %s", chat_id)
            break
        await asyncio.sleep(0.05)


async def notify_ready(bot):
    now = time.time()
    rows = db.execute(
        "SELECT user_id, crop_key, COUNT(*) AS n FROM plots "
        "WHERE ready_at <= ? AND notified = 0 GROUP BY user_id, crop_key", (now,)
    ).fetchall()
    by_user = {}
    for r in rows:
        if r["crop_key"] in CROPS:
            by_user.setdefault(r["user_id"], []).append((r["crop_key"], r["n"]))
    for uid, items in by_user.items():
        p = get_player(uid)
        if p is not None and p["notify"]:
            if now - _last_notify.get(uid, 0) < NOTIFY_GAP:
                continue    # подождём — накопится в одно сообщение
            await send_ready(bot, uid, p["name"], items)
            _last_notify[uid] = now
        db.execute("UPDATE plots SET notified = 1 WHERE user_id = ? AND ready_at <= ? AND notified = 0", (uid, now))
        db.commit()


async def notifier(bot):
    while True:
        try:
            await notify_ready(bot)
        except Exception:
            logging.exception("Ошибка рассылки уведомлений")
        await asyncio.sleep(NOTIFY_EVERY)


async def backup_loop():
    """Раз в 6 часов копия базы в DATA_DIR/backups (хранятся последние 8)."""
    while True:
        await asyncio.sleep(6 * 3600)
        try:
            make_backup(db)
        except Exception:
            logging.exception("Не удалось сделать копию базы")


# ==================== ОШИБКИ ====================
@dp.error()
async def on_error(event):
    """Любая ошибка в обработчике: пишем в лог и снимаем «часики» с кнопки, чтобы бот не казался зависшим."""
    logging.exception("Ошибка в обработчике: %s", event.exception)
    cq = event.update.callback_query
    if cq is not None:
        try:
            await cq.answer(tr(cq.from_user.id, "err_generic"))
        except Exception:
            pass
    return True


# ==================== ЗАПУСК ====================
def bot_commands(lang: str) -> list:
    keys = [("start", "cmd_start"), ("farm", "cmd_farm"), ("shop", "cmd_shop"), ("balance", "cmd_balance"),
            ("top", "cmd_top"), ("pay", "cmd_pay"), ("garden", "cmd_garden"), ("notify", "cmd_notify"), ("lang", "cmd_lang"), ("help", "cmd_help")]
    if not GARDEN_ON:
        keys = [kv for kv in keys if kv[0] != "garden"]
    if CASINO_ON:
        keys.insert(-1, ("casino", "cmd_casino"))
    return [BotCommand(command=c, description=tr(lang, k)) for c, k in keys]


async def set_bot_texts(bot):
    """Команды и описание бота на трёх языках (Телеграм сам покажет нужное по языку пользователя)."""
    # Команды ставим во ВСЕХ областях: Телеграм показывает самую узкую (группы, админы групп),
    # и старые команды из BotFather/прошлых версий иначе перекрывают новые.
    scopes = [BotCommandScopeDefault(), BotCommandScopeAllPrivateChats(),
              BotCommandScopeAllGroupChats(), BotCommandScopeAllChatAdministrators()]
    for scope in scopes:
        try:
            await bot.set_my_commands(bot_commands("ru"), scope=scope)
            for code in LANGS:
                await bot.set_my_commands(bot_commands(code), scope=scope, language_code=code)
        except Exception:
            logging.exception("Не удалось обновить команды бота (%s)", type(scope).__name__)
    try:
        await bot.set_my_description(tr("ru", "bot_desc", n=len(CROPS)))
        await bot.set_my_short_description(tr("ru", "bot_short"))
        for code in LANGS:
            await bot.set_my_description(tr(code, "bot_desc", n=len(CROPS)), language_code=code)
            await bot.set_my_short_description(tr(code, "bot_short"), language_code=code)
    except Exception:
        logging.exception("Не удалось обновить описание бота")


async def main():
    if not TOKEN:
        raise SystemExit("Нет токена: задай переменную окружения BOT_TOKEN (или положи его в token.txt)")

    logging.basicConfig(level=logging.INFO)
    bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))

    await set_bot_texts(bot)

    print(f"🚀 Бот запущен! База: {DB_PATH}")
    await bot.delete_webhook(drop_pending_updates=True)   # не разбирать нажатия, накопившиеся пока бот спал
    background = [asyncio.create_task(notifier(bot)), asyncio.create_task(backup_loop())]
    try:
        await dp.start_polling(bot)
    finally:
        for task in background:
            task.cancel()


if __name__ == "__main__":
    asyncio.run(main())
