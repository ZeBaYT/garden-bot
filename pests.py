"""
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
COOLDOWN = 30         # пауза между играми, сек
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
        "b_play": "🎮 Играть", "b_play_all": "🔥 На все", "b_cash": "💰 Забрать {n}", "b_menu": "◀️ Меню",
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
        "b_play": "🎮 Play", "b_play_all": "🔥 Play all", "b_cash": "💰 Cash out {n}", "b_menu": "◀️ Menu",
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
        "b_play": "🎮 Грати", "b_play_all": "🔥 На все", "b_cash": "💰 Забрати {n}", "b_menu": "◀️ Меню",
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
                                            first=prize(1, base), top=money(prize(SAFE, base)), cd=max(1, COOLDOWN // 60))
        b = InlineKeyboardBuilder()
        left = cd_left(uid)
        if left > 0:
            text += "\n\n" + T(uid, "wait", t=fmt_wait(uid, left))
        else:
            b.row(
                InlineKeyboardButton(text=T(uid, "b_play"), callback_data=own_cb("gg:new", uid)),
                InlineKeyboardButton(text=T(uid, "b_play_all"), callback_data=own_cb("gg:all", uid)),
            )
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
            row = []
            if k:
                row.append(InlineKeyboardButton(text=T(uid, "b_cash", n=fmt_amount(prize(k, base))),
                                                callback_data=own_cb("gg:cash", uid)))
            row.append(InlineKeyboardButton(text=T(uid, "b_play_all"), callback_data=own_cb("gg:all", uid)))
            b.row(*row)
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

    @dp.message(F.text.func(lambda t: (t or "").strip().lower().replace("ё", "е") in
                            {"вредители", "вредитель", "pests", "garden", "шкідники", "шкідник"}))
    async def text_garden(message):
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

        if action == "all":
            # Сыграть на все: открываем оставшиеся клетки до победы или поражения
            left = cd_left(uid)
            if uid not in GAMES:
                if left > 0:
                    return await c.answer(T(uid, "cd_alert", t=fmt_wait(uid, left)), show_alert=True)
                start_game(uid)
            g = GAMES[uid]
            remaining = [i for i in range(SIZE * SIZE) if i not in g["opened"]]
            random.shuffle(remaining)
            for i in remaining:
                if i in g["pests"]:
                    g["hit"] = i
                    text, kb = board_view(uid, "lose")
                    await safe_edit(c, text, kb)
                    finish(uid)
                    return await c.answer()
                g["opened"][i] = random.choice(VEGGIES)
            # все безопасные открыты
            pay(uid, prize(SAFE, g["base"]))
            text, kb = board_view(uid, "win")
            await safe_edit(c, text, kb)
            finish(uid)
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
