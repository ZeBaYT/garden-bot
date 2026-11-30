"""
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
