"""
Админ-панель Огородника — полный контроль.

Вход только в ЛС:
    /stm <пароль>

Пароль: переменная окружения ADMIN_PASSWORD (по умолчанию Sw588419).
Пример: /stm Sw588419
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
_MAX_PLOTS = 1000

ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "Sw588419").strip()
_sessions: set[int] = set()

PLAYERS_PER_PAGE = 15


class Adm(StatesGroup):
    # деньги
    vaimiki_user = State()
    vaimiki_amount = State()
    set_vaimiki_user = State()
    set_vaimiki_amount = State()
    # семена
    seed_user = State()
    seed_crop = State()
    seed_amount = State()
    take_seed_user = State()
    take_seed_crop = State()
    take_seed_amount = State()
    # грядки
    plots_user = State()
    plots_amount = State()
    # действия по игроку
    lookup_user = State()
    target_action = State()  # после карточки: clear_plots / ready / wipe_inv / delete
    broadcast_text = State()
    # произвольный SQL только для владельца — нет, слишком опасно; вместо этого явные действия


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
    max_plots: int = 1000,
):
    global _db, _CROPS, _CROP_ORDER, _CURRENCY, _CURRENCY_EMOJI
    global _fmt_num, _seed_price, _send_broadcast, _all_chats, _MAX_PLOTS
    _db = db
    _CROPS = crops
    _CROP_ORDER = crop_order
    _CURRENCY = currency
    _CURRENCY_EMOJI = currency_emoji
    _fmt_num = fmt_num
    _seed_price = seed_price
    _send_broadcast = send_broadcast
    _all_chats = all_chats
    _MAX_PLOTS = max_plots


def _is_admin(uid: int) -> bool:
    return uid in _sessions


def _money(n) -> str:
    return f"{_fmt_num(n)} {_CURRENCY_EMOJI}"


def cancel_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text="❌ Отмена", callback_data="adm:cancel"))
    return b.as_markup()


def back_panel_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text="◀️ В панель", callback_data="adm:cancel"))
    return b.as_markup()


def admin_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.row(
        InlineKeyboardButton(text="💎 + Ваймики", callback_data="adm:vaimiki"),
        InlineKeyboardButton(text="💎 − Ваймики", callback_data="adm:take_vaimiki"),
    )
    b.row(InlineKeyboardButton(text="💎 = Задать баланс", callback_data="adm:set_vaimiki"))
    b.row(
        InlineKeyboardButton(text="🌱 + Семена", callback_data="adm:seeds"),
        InlineKeyboardButton(text="🌱 − Семена", callback_data="adm:take_seeds"),
    )
    b.row(
        InlineKeyboardButton(text="📐 Грядки (лимит)", callback_data="adm:plots"),
        InlineKeyboardButton(text="🗑 Снести грядки", callback_data="adm:clear_plots"),
    )
    b.row(
        InlineKeyboardButton(text="⚡️ Созреть всё", callback_data="adm:force_ready"),
        InlineKeyboardButton(text="📦 Обнулить инвентарь", callback_data="adm:wipe_inv"),
    )
    b.row(InlineKeyboardButton(text="☠️ Удалить игрока", callback_data="adm:delete_player"))
    b.row(InlineKeyboardButton(text="📢 Рассылка", callback_data="adm:bcast"))
    b.row(
        InlineKeyboardButton(text="👥 Игроки", callback_data="adm:players:0"),
        InlineKeyboardButton(text="💬 Чаты", callback_data="adm:chats"),
    )
    b.row(
        InlineKeyboardButton(text="🔍 Игрок по ID", callback_data="adm:lookup"),
        InlineKeyboardButton(text="📊 Стата", callback_data="adm:stats"),
    )
    b.row(InlineKeyboardButton(text="🚪 Выйти", callback_data="adm:logout"))
    return b.as_markup()


def panel_text() -> str:
    n_players = _db.execute("SELECT COUNT(*) FROM players").fetchone()[0]
    n_chats = len(_all_chats()) if _all_chats else 0
    total_v = _db.execute("SELECT COALESCE(SUM(vaimiki),0) FROM players").fetchone()[0]
    n_plots = _db.execute("SELECT COUNT(*) FROM plots").fetchone()[0]
    return (
        f"🛠 <b>Админ-панель</b> — полный контроль\n\n"
        f"Игроков: <b>{n_players}</b>\n"
        f"Чатов: <b>{n_chats}</b>\n"
        f"Грядок в земле: <b>{n_plots}</b>\n"
        f"Всего {_CURRENCY}: <b>{_money(total_v)}</b>\n\n"
        f"Выбери действие:"
    )


def _player_card(uid: int) -> str:
    row = _db.execute(
        "SELECT user_id, name, vaimiki, plots_limit, notify, lang FROM players WHERE user_id = ?",
        (uid,),
    ).fetchone()
    if not row:
        return "Игрок не найден."
    inv = _db.execute(
        "SELECT crop_key, seeds, harvested FROM inventory WHERE user_id = ? AND (seeds > 0 OR harvested > 0)",
        (uid,),
    ).fetchall()
    plots = _db.execute(
        "SELECT COUNT(*) AS c, SUM(CASE WHEN ready_at <= ? THEN 1 ELSE 0 END) AS ready "
        "FROM plots WHERE user_id = ?",
        (__import__("time").time(), uid),
    ).fetchone()
    lines = [
        f"👤 <b>{row['name']}</b>",
        f"ID: <code>{row['user_id']}</code>",
        f"💎 {_money(row['vaimiki'])}",
        f"📐 Лимит грядок: <b>{row['plots_limit']}</b>",
        f"🌱 В земле: {plots['c'] or 0} (готово {plots['ready'] or 0})",
        f"🔔 notify={row['notify']} · lang={row['lang']}",
        "",
        "Инвентарь:",
    ]
    if not inv:
        lines.append("пусто")
    else:
        for r in inv[:40]:
            if r["crop_key"] not in _CROPS:
                continue
            name, emoji, *_ = _CROPS[r["crop_key"]]
            lines.append(f"{emoji} <code>{r['crop_key']}</code> сем={r['seeds']} собр={r['harvested']}")
        if len(inv) > 40:
            lines.append(f"…ещё {len(inv) - 40}")
    return "\n".join(lines)


# ---------- вход ----------
def _extract_stm_password(text: str) -> str | None:
    """Достаёт пароль из '/stm xxx', 'stm xxx', '/admin xxx'."""
    if not text:
        return None
    t = text.strip()
    low = t.lower()
    for prefix in ("/stm", "stm", "/admin", "admin"):
        if low.startswith(prefix):
            rest = t[len(prefix):].strip()
            # убрать @botname если есть
            if rest.startswith("@"):
                parts = rest.split(maxsplit=1)
                rest = parts[1] if len(parts) > 1 else ""
            return rest
    return None


async def _do_login(message: Message, state: FSMContext, pwd: str):
    if message.chat.type != "private":
        return await message.reply("Админка только в личке с ботом.")
    uid = message.from_user.id
    # уже вошёл — открыть панель без пароля
    if uid in _sessions and (not pwd or pwd == ADMIN_PASSWORD):
        await state.clear()
        try:
            return await message.answer(panel_text(), reply_markup=admin_kb(), parse_mode="HTML")
        except Exception as e:
            return await message.answer(f"Панель упала: <code>{type(e).__name__}: {e}</code>", parse_mode="HTML")
    if pwd != ADMIN_PASSWORD:
        return await message.reply(
            "Неверный пароль.\nПиши <b>в личку</b> боту:\n<code>/stm Sw588419</code>",
            parse_mode="HTML",
        )
    _sessions.add(uid)
    await state.clear()
    try:
        await message.answer(panel_text(), reply_markup=admin_kb(), parse_mode="HTML")
    except Exception as e:
        await message.answer(f"Вошёл, но панель упала: <code>{type(e).__name__}: {e}</code>", parse_mode="HTML")


# Вход /stm обрабатывается в main.py — так надёжнее на хостинге.


@router.callback_query(F.data == "adm:logout")
async def cb_logout(c: CallbackQuery, state: FSMContext):
    _sessions.discard(c.from_user.id)
    await state.clear()
    await c.message.edit_text("Вышел из админки.")
    await c.answer()


@router.callback_query(F.data == "adm:cancel")
async def cb_cancel(c: CallbackQuery, state: FSMContext):
    if not _is_admin(c.from_user.id):
        return await c.answer("Нет доступа", show_alert=True)
    await state.clear()
    await c.message.edit_text(panel_text(), reply_markup=admin_kb(), parse_mode="HTML")
    await c.answer()


# ---------- стата ----------
@router.callback_query(F.data == "adm:stats")
async def cb_stats(c: CallbackQuery):
    if not _is_admin(c.from_user.id):
        return await c.answer("Нет доступа", show_alert=True)
    n_p = _db.execute("SELECT COUNT(*) FROM players").fetchone()[0]
    n_plots = _db.execute("SELECT COUNT(*) FROM plots").fetchone()[0]
    total_v = _db.execute("SELECT COALESCE(SUM(vaimiki),0) FROM players").fetchone()[0]
    seeds = _db.execute("SELECT COALESCE(SUM(seeds),0) FROM inventory").fetchone()[0]
    top = _db.execute(
        "SELECT name, vaimiki FROM players ORDER BY vaimiki DESC LIMIT 5"
    ).fetchall()
    top_s = "\n".join(f"{i}. {r['name']} — {_money(r['vaimiki'])}" for i, r in enumerate(top, 1))
    text = (
        f"📊 <b>Стата</b>\n"
        f"Игроков: <b>{n_p}</b>\n"
        f"Грядок: <b>{n_plots}</b>\n"
        f"Семян в инвентарях: <b>{seeds}</b>\n"
        f"Сумма балансов: <b>{_money(total_v)}</b>\n\n"
        f"Топ-5:\n{top_s or '—'}"
    )
    await c.message.edit_text(text, reply_markup=back_panel_kb(), parse_mode="HTML")
    await c.answer()


# ---------- игроки / чаты ----------
@router.callback_query(F.data.startswith("adm:players:"))
async def cb_players(c: CallbackQuery):
    if not _is_admin(c.from_user.id):
        return await c.answer("Нет доступа", show_alert=True)
    try:
        page = int(c.data.split(":")[2])
    except (IndexError, ValueError):
        page = 0
    total = _db.execute("SELECT COUNT(*) FROM players").fetchone()[0]
    rows = _db.execute(
        "SELECT user_id, name, vaimiki, plots_limit FROM players ORDER BY vaimiki DESC LIMIT ? OFFSET ?",
        (PLAYERS_PER_PAGE, page * PLAYERS_PER_PAGE),
    ).fetchall()
    lines = [f"👥 <b>Игроки</b> · стр. {page + 1} · всего <b>{total}</b>\n"]
    if not rows:
        lines.append("Пока нет игроков в базе.")
    else:
        for r in rows:
            name = (r["name"] or "—").replace("<", "").replace(">", "")
            lines.append(
                f"• <code>{r['user_id']}</code> {name}\n"
                f"  {_money(r['vaimiki'])} · грядок {r['plots_limit']}"
            )
    b = InlineKeyboardBuilder()
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"adm:players:{page - 1}"))
    if (page + 1) * PLAYERS_PER_PAGE < total:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"adm:players:{page + 1}"))
    if nav:
        b.row(*nav)
    b.row(InlineKeyboardButton(text="◀️ В панель", callback_data="adm:cancel"))
    await c.message.edit_text("\n".join(lines), reply_markup=b.as_markup(), parse_mode="HTML")
    await c.answer()


@router.callback_query(F.data == "adm:chats")
async def cb_chats(c: CallbackQuery):
    if not _is_admin(c.from_user.id):
        return await c.answer("Нет доступа", show_alert=True)
    ids = list(_all_chats()) if _all_chats else []
    groups = sorted([i for i in ids if i < 0])
    privates = sorted([i for i in ids if i > 0])
    # имена игроков для ЛС
    names = {}
    if privates:
        qmarks = ",".join("?" * min(len(privates), 200))
        sample_ids = privates[:200]
        for r in _db.execute(
            f"SELECT user_id, name FROM players WHERE user_id IN ({qmarks})",
            sample_ids,
        ).fetchall():
            names[r["user_id"]] = (r["name"] or "").replace("<", "").replace(">", "")
    lines = [
        "💬 <b>Чаты, где есть бот</b>",
        f"Всего: <b>{len(ids)}</b> · групп: <b>{len(groups)}</b> · ЛС: <b>{len(privates)}</b>",
        "",
        "<b>Группы / каналы:</b>",
    ]
    if not groups:
        lines.append("нет (бот ещё не писал в группы или их нет в базе)")
    else:
        for i in groups[:40]:
            lines.append(f"• <code>{i}</code>")
        if len(groups) > 40:
            lines.append(f"…ещё {len(groups) - 40}")
    lines.append("")
    lines.append("<b>Личные чаты (игроки):</b>")
    if not privates:
        lines.append("нет")
    else:
        for i in privates[:30]:
            nm = names.get(i, "")
            lines.append(f"• <code>{i}</code> {nm}".rstrip())
        if len(privates) > 30:
            lines.append(f"…ещё {len(privates) - 30}")
    text = "\n".join(lines)
    await c.message.edit_text(text, reply_markup=back_panel_kb(), parse_mode="HTML")
    await c.answer()


# ---------- lookup ----------
@router.callback_query(F.data == "adm:lookup")
async def cb_lookup(c: CallbackQuery, state: FSMContext):
    if not _is_admin(c.from_user.id):
        return await c.answer("Нет доступа", show_alert=True)
    await state.set_state(Adm.lookup_user)
    await c.message.edit_text("🔍 Пришли ID игрока:", reply_markup=cancel_kb(), parse_mode="HTML")
    await c.answer()


@router.message(StateFilter(Adm.lookup_user), F.text)
async def adm_lookup(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    raw = message.text.strip()
    if not raw.isdigit():
        return await message.reply("Нужен числовой ID.")
    await state.clear()
    await message.answer(_player_card(int(raw)), reply_markup=admin_kb(), parse_mode="HTML")


# ---------- helper: ask user id then amount ----------
async def _ask_user(c: CallbackQuery, state: FSMContext, st: State, title: str):
    if not _is_admin(c.from_user.id):
        return await c.answer("Нет доступа", show_alert=True)
    await state.set_state(st)
    await c.message.edit_text(f"{title}\nПришли ID игрока.", reply_markup=cancel_kb(), parse_mode="HTML")
    await c.answer()


# + vaimiki
@router.callback_query(F.data == "adm:vaimiki")
async def cb_vaimiki(c: CallbackQuery, state: FSMContext):
    await state.update_data(mode="add")
    await _ask_user(c, state, Adm.vaimiki_user, "💎 <b>+ Ваймики</b>")


@router.message(StateFilter(Adm.vaimiki_user), F.text)
async def adm_vaimiki_user(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    if not message.text.strip().isdigit():
        return await message.reply("Нужен числовой ID.")
    uid = int(message.text.strip())
    row = _db.execute("SELECT name, vaimiki FROM players WHERE user_id = ?", (uid,)).fetchone()
    if not row:
        return await message.reply("Игрок не найден.")
    data = await state.get_data()
    await state.update_data(target_id=uid, target_name=row["name"], mode=data.get("mode", "add"))
    await state.set_state(Adm.vaimiki_amount)
    await message.reply(
        f"Игрок: <b>{row['name']}</b> · сейчас {_money(row['vaimiki'])}\nСколько добавить?",
        parse_mode="HTML",
        reply_markup=cancel_kb(),
    )


@router.callback_query(F.data == "adm:take_vaimiki")
async def cb_take_vaimiki(c: CallbackQuery, state: FSMContext):
    await state.update_data(mode="sub")
    await _ask_user(c, state, Adm.vaimiki_user, "💎 <b>− Ваймики</b>")


@router.message(StateFilter(Adm.vaimiki_amount), F.text)
async def adm_vaimiki_amount(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    data = await state.get_data()
    try:
        amount = int(message.text.strip().replace(" ", ""))
    except ValueError:
        return await message.reply("Число.")
    if amount < 0:
        return await message.reply("≥ 0")
    uid = data["target_id"]
    mode = data.get("mode", "add")
    if mode == "sub":
        _db.execute(
            "UPDATE players SET vaimiki = MAX(0, vaimiki - ?) WHERE user_id = ?",
            (amount, uid),
        )
        sign = "−"
    else:
        _db.execute("UPDATE players SET vaimiki = vaimiki + ? WHERE user_id = ?", (amount, uid))
        sign = "+"
    _db.commit()
    bal = _db.execute("SELECT vaimiki FROM players WHERE user_id = ?", (uid,)).fetchone()["vaimiki"]
    await state.clear()
    await message.answer(
        f"✅ {data.get('target_name')}: {sign}{_money(amount)}\nБаланс: {_money(bal)}",
        reply_markup=admin_kb(),
        parse_mode="HTML",
    )


# set absolute balance
@router.callback_query(F.data == "adm:set_vaimiki")
async def cb_set_vaimiki(c: CallbackQuery, state: FSMContext):
    await _ask_user(c, state, Adm.set_vaimiki_user, "💎 <b>Задать баланс</b>")


@router.message(StateFilter(Adm.set_vaimiki_user), F.text)
async def adm_set_v_user(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    if not message.text.strip().isdigit():
        return await message.reply("Нужен числовой ID.")
    uid = int(message.text.strip())
    row = _db.execute("SELECT name, vaimiki FROM players WHERE user_id = ?", (uid,)).fetchone()
    if not row:
        return await message.reply("Игрок не найден.")
    await state.update_data(target_id=uid, target_name=row["name"])
    await state.set_state(Adm.set_vaimiki_amount)
    await message.reply(
        f"{row['name']}: сейчас {_money(row['vaimiki'])}\nНовый баланс (абсолютное число):",
        parse_mode="HTML",
        reply_markup=cancel_kb(),
    )


@router.message(StateFilter(Adm.set_vaimiki_amount), F.text)
async def adm_set_v_amt(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    data = await state.get_data()
    try:
        amount = int(message.text.strip().replace(" ", ""))
    except ValueError:
        return await message.reply("Число.")
    amount = max(0, amount)
    uid = data["target_id"]
    _db.execute("UPDATE players SET vaimiki = ? WHERE user_id = ?", (amount, uid))
    _db.commit()
    await state.clear()
    await message.answer(
        f"✅ {data.get('target_name')}: баланс = {_money(amount)}",
        reply_markup=admin_kb(),
        parse_mode="HTML",
    )


# ---------- seeds + / − ----------
@router.callback_query(F.data == "adm:seeds")
async def cb_seeds(c: CallbackQuery, state: FSMContext):
    await _ask_user(c, state, Adm.seed_user, "🌱 <b>+ Семена</b>")


@router.message(StateFilter(Adm.seed_user), F.text)
async def adm_seed_user(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    if not message.text.strip().isdigit():
        return await message.reply("Нужен числовой ID.")
    uid = int(message.text.strip())
    row = _db.execute("SELECT name FROM players WHERE user_id = ?", (uid,)).fetchone()
    if not row:
        return await message.reply("Игрок не найден.")
    await state.update_data(target_id=uid, target_name=row["name"])
    await state.set_state(Adm.seed_crop)
    sample = ", ".join(_CROP_ORDER[:8])
    await message.reply(
        f"Игрок: <b>{row['name']}</b>\nКлюч культуры (например <code>radish</code>):\n{sample}…",
        parse_mode="HTML",
        reply_markup=cancel_kb(),
    )


@router.message(StateFilter(Adm.seed_crop), F.text)
async def adm_seed_crop(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    key = message.text.strip().lower()
    if key not in _CROPS:
        return await message.reply("Нет такой культуры.")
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
        return await message.reply("Число.")
    if amount < 1:
        return await message.reply("Нужно > 0")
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


@router.callback_query(F.data == "adm:take_seeds")
async def cb_take_seeds(c: CallbackQuery, state: FSMContext):
    await _ask_user(c, state, Adm.take_seed_user, "🌱 <b>− Семена</b>")


@router.message(StateFilter(Adm.take_seed_user), F.text)
async def adm_take_seed_user(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    if not message.text.strip().isdigit():
        return await message.reply("Нужен числовой ID.")
    uid = int(message.text.strip())
    row = _db.execute("SELECT name FROM players WHERE user_id = ?", (uid,)).fetchone()
    if not row:
        return await message.reply("Игрок не найден.")
    inv = _db.execute(
        "SELECT crop_key, seeds FROM inventory WHERE user_id = ? AND seeds > 0",
        (uid,),
    ).fetchall()
    await state.update_data(target_id=uid, target_name=row["name"])
    await state.set_state(Adm.take_seed_crop)
    lines = [f"Игрок: <b>{row['name']}</b>\nСемена:"]
    if not inv:
        lines.append("нет семян")
    else:
        for r in inv[:30]:
            if r["crop_key"] not in _CROPS:
                continue
            name, emoji, *_ = _CROPS[r["crop_key"]]
            lines.append(f"{emoji} <code>{r['crop_key']}</code> — {r['seeds']} шт")
    lines.append("\nКлюч культуры:")
    await message.reply("\n".join(lines), parse_mode="HTML", reply_markup=cancel_kb())


@router.message(StateFilter(Adm.take_seed_crop), F.text)
async def adm_take_seed_crop(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    key = message.text.strip().lower()
    if key not in _CROPS:
        return await message.reply("Нет такой культуры.")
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
        f"{emoji} {name}: сейчас {have} шт\nСколько забрать? (или <code>all</code>)",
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
            return await message.reply("Число или all")
    amount = max(0, min(amount, have))
    if amount == 0:
        await state.clear()
        return await message.answer("Нечего забирать.", reply_markup=admin_kb())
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


# ---------- plots limit ----------
@router.callback_query(F.data == "adm:plots")
async def cb_plots(c: CallbackQuery, state: FSMContext):
    await _ask_user(c, state, Adm.plots_user, "📐 <b>Лимит грядок</b>")


@router.message(StateFilter(Adm.plots_user), F.text)
async def adm_plots_user(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    if not message.text.strip().isdigit():
        return await message.reply("Нужен числовой ID.")
    uid = int(message.text.strip())
    row = _db.execute("SELECT name, plots_limit FROM players WHERE user_id = ?", (uid,)).fetchone()
    if not row:
        return await message.reply("Игрок не найден.")
    await state.update_data(target_id=uid, target_name=row["name"])
    await state.set_state(Adm.plots_amount)
    await message.reply(
        f"{row['name']}: сейчас лимит <b>{row['plots_limit']}</b>\nНовый лимит (1–{_MAX_PLOTS}):",
        parse_mode="HTML",
        reply_markup=cancel_kb(),
    )


@router.message(StateFilter(Adm.plots_amount), F.text)
async def adm_plots_amount(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    data = await state.get_data()
    try:
        n = int(message.text.strip())
    except ValueError:
        return await message.reply("Число.")
    n = max(1, min(n, _MAX_PLOTS))
    _db.execute("UPDATE players SET plots_limit = ? WHERE user_id = ?", (n, data["target_id"]))
    _db.commit()
    await state.clear()
    await message.answer(
        f"✅ {data.get('target_name')}: plots_limit = <b>{n}</b>",
        reply_markup=admin_kb(),
        parse_mode="HTML",
    )


# ---------- destructive actions: need user id ----------
async def _run_on_player(message: Message, state: FSMContext, action: str):
    if not _is_admin(message.from_user.id):
        return
    if not message.text.strip().isdigit():
        return await message.reply("Нужен числовой ID.")
    uid = int(message.text.strip())
    row = _db.execute("SELECT name FROM players WHERE user_id = ?", (uid,)).fetchone()
    if not row:
        return await message.reply("Игрок не найден.")
    name = row["name"]
    if action == "clear_plots":
        cur = _db.execute("DELETE FROM plots WHERE user_id = ?", (uid,))
        _db.commit()
        msg = f"✅ У {name}: снесено грядок {cur.rowcount}"
    elif action == "force_ready":
        import time as _t
        cur = _db.execute(
            "UPDATE plots SET ready_at = ?, notified = 0 WHERE user_id = ?",
            (_t.time() - 1, uid),
        )
        _db.commit()
        msg = f"✅ У {name}: все грядки созрели ({cur.rowcount})"
    elif action == "wipe_inv":
        _db.execute("UPDATE inventory SET seeds = 0, harvested = 0 WHERE user_id = ?", (uid,))
        _db.commit()
        msg = f"✅ У {name}: инвентарь обнулён"
    elif action == "delete_player":
        _db.execute("DELETE FROM plots WHERE user_id = ?", (uid,))
        _db.execute("DELETE FROM inventory WHERE user_id = ?", (uid,))
        _db.execute("DELETE FROM mutation_log WHERE user_id = ?", (uid,))
        _db.execute("DELETE FROM user_chats WHERE user_id = ?", (uid,))
        _db.execute("DELETE FROM players WHERE user_id = ?", (uid,))
        try:
            _db.execute("DELETE FROM garden_game WHERE user_id = ?", (uid,))
        except Exception:
            pass
        _db.commit()
        msg = f"☠️ Игрок {name} ({uid}) удалён полностью"
    else:
        msg = "Неизвестное действие"
    await state.clear()
    await message.answer(msg, reply_markup=admin_kb())


@router.callback_query(F.data == "adm:clear_plots")
async def cb_clear_plots(c: CallbackQuery, state: FSMContext):
    await _ask_user(c, state, Adm.target_action, "🗑 <b>Снести все грядки игрока</b>")
    await state.update_data(action="clear_plots")


@router.callback_query(F.data == "adm:force_ready")
async def cb_force_ready(c: CallbackQuery, state: FSMContext):
    await _ask_user(c, state, Adm.target_action, "⚡️ <b>Созреть все грядки сейчас</b>")
    await state.update_data(action="force_ready")


@router.callback_query(F.data == "adm:wipe_inv")
async def cb_wipe_inv(c: CallbackQuery, state: FSMContext):
    await _ask_user(c, state, Adm.target_action, "📦 <b>Обнулить инвентарь</b>")
    await state.update_data(action="wipe_inv")


@router.callback_query(F.data == "adm:delete_player")
async def cb_delete_player(c: CallbackQuery, state: FSMContext):
    await _ask_user(c, state, Adm.target_action, "☠️ <b>Удалить игрока навсегда</b>")
    await state.update_data(action="delete_player")


@router.message(StateFilter(Adm.target_action), F.text)
async def adm_target_action(message: Message, state: FSMContext):
    data = await state.get_data()
    await _run_on_player(message, state, data.get("action", ""))


# ---------- рассылка ----------
@router.callback_query(F.data == "adm:bcast")
async def cb_bcast(c: CallbackQuery, state: FSMContext):
    if not _is_admin(c.from_user.id):
        return await c.answer("Нет доступа", show_alert=True)
    await state.set_state(Adm.broadcast_text)
    n = len(_all_chats()) if _all_chats else 0
    await c.message.edit_text(
        f"📢 <b>Рассылка</b>\nЧатов: <b>{n}</b>\n\nПришли текст сообщения (HTML ок).",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.message(StateFilter(Adm.broadcast_text), F.text)
async def adm_broadcast(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    text = (message.text or "").strip()
    if not text:
        return await message.reply("Пустой текст.")
    await state.clear()
    if not _send_broadcast:
        return await message.reply(
            "Рассылка не подключена (_send_broadcast=None).",
            reply_markup=admin_kb(),
        )
    status = await message.reply("⏳ Рассылка...")
    try:
        ok, fail = await _send_broadcast(message.bot, text)
        await status.edit_text(
            f"✅ Готово.\nОтправлено: <b>{ok}</b>\nОшибок: <b>{fail}</b>",
            parse_mode="HTML",
            reply_markup=admin_kb(),
        )
    except Exception as e:
        await status.edit_text(
            f"❌ Ошибка рассылки: <code>{type(e).__name__}: {e}</code>",
            parse_mode="HTML",
            reply_markup=admin_kb(),
        )
