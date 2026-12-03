"""
Огородник — минималистичная ферма Ваймиков.
Всё через текст: «сбор», «посадить все», «баланс».
Мини-игры без потолка ставки. База данных совместима с 3.1.
Запуск: BOT_TOKEN=... python main.py
"""

import asyncio
import html
import logging
import os
import random
import shutil
import sqlite3
import time
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.types import (
    Message, CallbackQuery, BotCommand,
    BotCommandScopeDefault, BotCommandScopeAllPrivateChats,
    BotCommandScopeAllGroupChats, BotCommandScopeAllChatAdministrators,
    InlineKeyboardMarkup, InlineKeyboardButton,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

# ==================== ТОКЕН / ПУТИ ====================
def _load_token() -> str:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token and os.path.exists("token.txt"):
        with open("token.txt", encoding="utf-8") as f:
            token = f.read().strip()
    return token

TOKEN = _load_token()
# База рядом с main.py, если DATA_DIR не задан — чтобы при другом cwd прогресс не «обнулялся»
_BASE = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("DATA_DIR", str(_BASE)))
DATA_DIR.mkdir(parents=True, exist_ok=True)
# Явный путь к базе (чтобы не потерять прогресс при смене папки)
DB_PATH = Path(os.getenv("FARM_DB", str(DATA_DIR / "farm.db")))

CURRENCY = "Ваймики"
CURRENCY_EMOJI = "💎"
START_PLOTS = 5
MAX_PLOTS_LIMIT = 1000
START_VAIMIKI = 30
START_SEEDS = {"radish": 3, "lettuce": 2}

PRICE_GROWTH = 0.05
SEED_PRICE_MULT = 2
TIER_SPAN = 99
GROW_MIN_FIRST = 15
GROW_MIN_PER_TIER = 165
YIELD_AVG_FIRST = 8
YIELD_AVG_PER_TIER = 6
WEIGHT_POWER = 1.5
GIANT_CHANCE = 0.03

LANGS = ("ru", "en", "uk")
DEFAULT_LANG = "ru"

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


def _build_crops() -> dict:
    crops = {}
    value = 0
    for i, (key, ru, _en, _uk, emoji, _kg) in enumerate(CROP_LIST):
        value = 1 if i == 0 else value + max(1, round(value * PRICE_GROWTH))
        t = i / TIER_SPAN
        grow_min = 5 * round((GROW_MIN_FIRST + GROW_MIN_PER_TIER * t) / 5)
        avg_yield = YIELD_AVG_FIRST + YIELD_AVG_PER_TIER * t
        crops[key] = (ru, emoji, value, grow_min * 60, round(avg_yield * 0.7), round(avg_yield * 1.3))
    return crops

CROPS = _build_crops()
CROP_ORDER = [row[0] for row in CROP_LIST]
CROP_NAMES = {row[0]: {"ru": row[1], "en": row[2], "uk": row[3]} for row in CROP_LIST}
BASE_WEIGHT = {row[0]: row[5] for row in CROP_LIST}
NAME_TO_KEY = {}
for k, names in CROP_NAMES.items():
    for lang, name in names.items():
        NAME_TO_KEY[name.lower()] = k
    NAME_TO_KEY[k] = k


def seed_price(key: str) -> int:
    return CROPS[key][2] * SEED_PRICE_MULT


def plot_price(current_plots: int) -> int:
    return round(12 * current_plots * (1 + current_plots / 50))


def fmt_num(n) -> str:
    return f"{int(n):,}".replace(",", " ")


def money(n) -> str:
    return f"{fmt_num(n)} {CURRENCY_EMOJI}"


def esc(x) -> str:
    return html.escape(str(x))


# ==================== МУТАЦИИ ====================
MUTATIONS = {
    "wet":     ("Мокрый",   "💧", 2,   12.0),
    "chilled": ("Холодный", "❄️", 3,   6.0),
    "moonlit": ("Лунный",   "🌙", 5,   3.0),
    "golden":  ("Золотой",  "✨", 10,  1.2),
    "frozen":  ("Ледяной",  "🧊", 20,  0.5),
    "rainbow": ("Радужный", "🌈", 50,  0.15),
    "thunder": ("Громовой", "⚡", 100, 0.04),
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
    r = random.random() * 100
    acc = 0.0
    for key, (_, _, _, chance) in MUTATIONS.items():
        acc += chance
        if r < acc:
            return key
    return None


def roll_fruit(crop_key: str):
    if random.random() < GIANT_CHANCE:
        ratio = random.uniform(1.8, 3.0)
    else:
        ratio = random.uniform(0.6, 1.4)
    mut = roll_mutation()
    mult = MUTATIONS[mut][2] if mut else 1
    value = CROPS[crop_key][2] * (ratio ** WEIGHT_POWER) * mult
    return BASE_WEIGHT[crop_key] * ratio, mut, value


def roll_harvest(crop_keys):
    per_crop = {}
    muts = {}
    best = []
    for crop in crop_keys:
        ymin, ymax = CROPS[crop][4], CROPS[crop][5]
        d = per_crop.setdefault(crop, {"amt": 0, "value": 0.0, "best_w": 0.0})
        for _ in range(random.randint(ymin, ymax)):
            w, mut, val = roll_fruit(crop)
            d["amt"] += 1
            d["value"] += val
            d["best_w"] = max(d["best_w"], w)
            if mut:
                muts[mut] = muts.get(mut, 0) + 1
            best.append((val, crop, w, mut))
    best.sort(reverse=True)
    return per_crop, muts, best[:3]


# ==================== БАЗА (схема 3.1 без изменений) ====================
db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row
db.execute("PRAGMA journal_mode=WAL")
db.execute("PRAGMA synchronous=NORMAL")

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
db.execute("""
CREATE TABLE IF NOT EXISTS mutation_log (
    user_id      INTEGER,
    mutation_key TEXT,
    count        INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, mutation_key)
)
""")
db.execute("""
CREATE TABLE IF NOT EXISTS user_chats (
    user_id INTEGER,
    chat_id INTEGER,
    PRIMARY KEY (user_id, chat_id)
)
""")
db.execute("CREATE INDEX IF NOT EXISTS idx_plots_user ON plots (user_id)")
db.commit()


def make_backup(conn):
    backup_dir = DATA_DIR / "backups"
    backup_dir.mkdir(exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    dest = backup_dir / f"farm_{ts}.db"
    shutil.copy2(DB_PATH, dest)
    files = sorted(backup_dir.glob("farm_*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[8:]:
        try:
            old.unlink()
        except OSError:
            pass


# ==================== ТЕКСТЫ (короткие) ====================
T = {
    "ru": {
        "start": (
            "🌱 <b>Добро пожаловать в Огородник!</b>\n\n"
            "Это ферма Ваймиков прямо в Телеграме.\n"
            "Сажай, собирай урожай, лови мутации и играй в мини-игры.\n\n"
            "💰 У тебя: <b>{coins}</b>\n"
            "📐 Грядки: <b>{plots}/{limit}</b> · готово: <b>{ready}</b>\n\n"
            "👇 Кнопки внизу: ферма, магазин, грядки, профиль.\n"
            "Или пиши: <b>сбор</b> · <b>посадить все</b> · <b>/help</b>"
        ),
        "help": (
            "📖 <b>Все команды бота</b>\n\n"
            "<b>Ферма</b>\n"
            "/farm — статус фермы\n"
            "/harvest или <code>сбор</code> — собрать урожай\n"
            "/plant или <code>посадить все</code> — засадить грядки\n"
            "/shop или <code>магазин</code> — семена\n"
            "<code>купить редис 5</code> — купить семена\n"
            "/balance или <code>баланс</code> — деньги и грядки\n"
            "/plots или <code>грядки</code> / <code>грядки 5</code> — купить грядки пачками\n"
            "/top — рейтинг игроков\n\n"
            "<b>Мини-игры</b>\n"
            "/casino · <code>казино 100</code> / <code>казино все</code> — слоты 🎰\n"
            "<code>рыбалка</code> — бесплатная рыбалка\n"
            "/garden · <code>вредители</code> — игра на поле (можно сыграть на все)\n\n"
            "<b>Прочее</b>\n"
            "/start — это приветствие\n"
            "/help — эта справка\n"
            "/lang ru|en|uk — язык\n\n"
            "Добавь бота в группу (кнопка ниже после /start) — он напишет, когда урожай созреет."
        ),
        "add_chat": "➕ Добавить бота в чат",
        "harvest_ok": "🧺 <b>Собрано</b>\n{body}\n\n💰 +{gain} · баланс {bal}",
        "harvest_empty": "Грядки пустые или ещё не созрели. Напиши <b>посадить все</b> или подожди.",
        "plant_ok": "🌱 Посажено: {body}\nСвободно грядок: {free}",
        "plant_nofree": "Все грядки заняты. Сначала <b>сбор</b> или купи: <b>грядки</b>",
        "plant_noseeds": "Нет семян. <b>магазин</b> или <code>купить редис 5</code>",
        "bal": "💰 {coins}\n📐 Грядки: {used}/{limit} (свободно {free})\n✅ Готово: {ready}\n🌱 Семена: {seeds}",
        "shop_head": "🛒 <b>Магазин</b> · {coins}\n{a}–{b} из {n} · чем дальше, тем выгоднее · 🔒 не хватает",
        "buy_ok": "✅ +{n} {em} {name} за {cost}. Баланс {bal}",
        "buy_nomoney": "Не хватает. Нужно {need}, у тебя {have}",
        "buy_bad": "Не понял. Пример: <code>купить редис 5</code>",
        "plots_ok": "📐 Грядок теперь {n} (+{bought}). −{cost}. Баланс {bal}",
        "plots_max": "Уже максимум грядок ({max}).",
        "plots_need": "Следующая грядка: {price}. У тебя {have}",
        "plots_menu": "📐 <b>Грядки</b>\nСейчас: {n}/{max}\nСледующая: {price}\nБаланс: {bal}\n\nВыбери сколько купить:",
        "top_head": "🏆 Топ по Ваймикам\n{rows}",
        "ready": "🌱 {who}урожай созрел!\n{items}\nГотово грядок: <b>{n}</b>\nНапиши <b>сбор</b> или нажми кнопку.",
        "coin_win": "🪙 Орёл! +{profit} (ставка {bet}) · {bal}",
        "coin_lose": "🪙 Решка… −{bet} · {bal}",
        "dice_win": "🎲 Ты {you} · бот {bot} → +{profit} · {bal}",
        "dice_lose": "🎲 Ты {you} · бот {bot} → −{bet} · {bal}",
        "dice_draw": "🎲 Ничья {you}:{bot}. Ставка вернулась · {bal}",
        "rps_win": "✊ {you} vs {bot} — победа! +{profit} · {bal}",
        "rps_lose": "✊ {you} vs {bot} — поражение −{bet} · {bal}",
        "rps_draw": "✊ {you} vs {bot} — ничья, ставка вернулась · {bal}",
        "rps_bad": "Пиши: кнб камень|ножницы|бумага 50",
        "rou_win": "🎡 Выпало {res}! +{profit} · {bal}",
        "rou_lose": "🎡 Выпало {res}. −{bet} · {bal}",
        "rou_bad": "Пиши: рулетка красное|чёрное|зеро 50",
        "guess_prompt": "🔢 Загадал число 1–5. Пиши: угадай 3 50",
        "guess_win": "🎯 Угадал {n}! +{profit} · {bal}",
        "guess_lose": "🎯 Было {secret}, ты {n}. −{bet} · {bal}",
        "fish_ok": "🎣 {catch}\n💰 +{gain} · {bal}",
        "fish_miss": "🎣 Пусто… В следующий раз!",
        "bad_bet": "Ставка от 1",
        "nomoney": "Не хватает. У тебя {have}",
        "busy": "Подожди, ещё крутится…",
        "lang_set": "Язык: русский",
        "err": "Что-то пошло не так",
        "cmd_start": "старт",
        "cmd_help": "помощь",
        "cmd_top": "топ",
        "bot_desc": "🌱 Ферма в Телеграме: пиши «сбор» и «посадить все». 100 культур, мутации, казино без потолка ставки.",
        "bot_short": "Ферма: сбор · посадить все · казино",
    },
    "en": {
        "start": (
            "🌱 <b>Welcome to Vaimik Farm!</b>\n\n"
            "Plant, harvest, mutations and mini-games in Telegram.\n\n"
            "💰 You have: <b>{coins}</b>\n"
            "📐 Plots: <b>{plots}/{limit}</b> · ready: <b>{ready}</b>\n\n"
            "👉 Tap /help for all commands.\n"
            "Or type: <b>harvest</b> · <b>plant all</b> · <b>balance</b>"
        ),
        "help": (
            "📖 <b>All commands</b>\n\n"
            "<b>Farm</b>\n"
            "/farm — status\n"
            "/harvest or <code>harvest</code>\n"
            "/plant or <code>plant all</code>\n"
            "/shop · /balance · /plots · /top\n\n"
            "<b>Games</b>\n"
            "/casino · <code>casino 100</code> / <code>casino all</code> — slots 🎰\n"
            "<code>fish</code> — free fishing\n"
            "/garden · pests game (can play for all)\n\n"
            "/start · /help · /lang en"
        ),
        "add_chat": "➕ Add bot to a group",
        "harvest_ok": "🧺 <b>Harvested</b>\n{body}\n\n💰 +{gain} · {bal}",
        "harvest_empty": "Nothing ready. Type <b>plant all</b> or wait.",
        "plant_ok": "🌱 Planted: {body}\nFree plots: {free}",
        "plant_nofree": "No free plots. <b>harvest</b> or buy <b>plots</b>",
        "plant_noseeds": "No seeds. <b>shop</b>",
        "bal": "💰 {coins}\n📐 Plots: {used}/{limit} (free {free})\n✅ Ready: {ready}\n🌱 Seeds: {seeds}",
        "shop_head": "🛒 <b>Shop</b> · {coins}\n{a}–{b} of {n} · the further, the better · 🔒 not enough",
        "buy_ok": "✅ +{n} {em} {name} for {cost}. {bal}",
        "buy_nomoney": "Need {need}, have {have}",
        "buy_bad": "Example: <code>buy radish 5</code>",
        "plots_ok": "📐 Plots now {n} (+{bought}). −{cost}. {bal}",
        "plots_max": "Max plots ({max}).",
        "plots_need": "Next plot: {price}. You have {have}",
        "plots_menu": "📐 <b>Plots</b>\nNow: {n}/{max}\nNext: {price}\nBalance: {bal}\n\nChoose how many to buy:",
        "top_head": "🏆 Top\n{rows}",
        "ready": "🌱 {who}crops are ready!\n{items}\nReady plots: <b>{n}</b>\nType <b>harvest</b>",
        "coin_win": "🪙 Heads! +{profit} (bet {bet}) · {bal}",
        "coin_lose": "🪙 Tails… −{bet} · {bal}",
        "dice_win": "🎲 You {you} · bot {bot} → +{profit} · {bal}",
        "dice_lose": "🎲 You {you} · bot {bot} → −{bet} · {bal}",
        "dice_draw": "🎲 Draw {you}:{bot}. Bet returned · {bal}",
        "rps_win": "✊ {you} vs {bot} — win! +{profit} · {bal}",
        "rps_lose": "✊ {you} vs {bot} — lose −{bet} · {bal}",
        "rps_draw": "✊ {you} vs {bot} — draw · {bal}",
        "rps_bad": "Type: rps rock|paper|scissors 50",
        "rou_win": "🎡 {res}! +{profit} · {bal}",
        "rou_lose": "🎡 {res}. −{bet} · {bal}",
        "rou_bad": "Type: roulette red|black|zero 50",
        "guess_prompt": "🔢 Number 1–5: guess 3 50",
        "guess_win": "🎯 {n}! +{profit} · {bal}",
        "guess_lose": "🎯 Was {secret}, you {n}. −{bet} · {bal}",
        "fish_ok": "🎣 {catch}\n💰 +{gain} · {bal}",
        "fish_miss": "🎣 Nothing…",
        "bad_bet": "Min bet 1",
        "nomoney": "Not enough. You have {have}",
        "busy": "Still spinning…",
        "lang_set": "Language: English",
        "err": "Error",
        "cmd_start": "start",
        "cmd_help": "help",
        "cmd_top": "top",
        "bot_desc": "Farm in Telegram: type harvest & plant all. 100 crops, mutations, casino no max bet.",
        "bot_short": "Farm: harvest · plant all · casino",
    },
    "uk": {
        "start": (
            "🌱 <b>Ласкаво просимо до Огородника!</b>\n\n"
            "Ферма Ваймиків у Телеграмі.\n\n"
            "💰 У тебе: <b>{coins}</b>\n"
            "📐 Грядки: <b>{plots}/{limit}</b> · готово: <b>{ready}</b>\n\n"
            "👉 Натисни /help — усі команди.\n"
            "Або пиши: <b>збір</b> · <b>посадити все</b> · <b>баланс</b>"
        ),
        "help": (
            "📖 <b>Усі команди</b>\n\n"
            "/farm · /harvest · /plant · /shop · /balance · /plots · /top\n"
            "Міні-ігри: казино, рибалка, /garden (шкідники)\n"
            "/start · /help · /lang uk"
        ),
        "add_chat": "➕ Додати бота в чат",
        "harvest_ok": "🧺 <b>Зібрано</b>\n{body}\n\n💰 +{gain} · {bal}",
        "harvest_empty": "Нічого немає. Напиши <b>посадити все</b>.",
        "plant_ok": "🌱 Посаджено: {body}\nВільно: {free}",
        "plant_nofree": "Грядки зайняті. <b>збір</b> або <b>грядки</b>",
        "plant_noseeds": "Немає насіння. <b>магазин</b>",
        "bal": "💰 {coins}\n📐 Грядки: {used}/{limit} (вільно {free})\n✅ Готово: {ready}\n🌱 Насіння: {seeds}",
        "shop_head": "🛒 <b>Магазин</b> · {coins}\n{a}–{b} із {n} · чим далі, тим вигідніше · 🔒 не вистачає",
        "buy_ok": "✅ +{n} {em} {name} за {cost}. {bal}",
        "buy_nomoney": "Потрібно {need}, у тебе {have}",
        "buy_bad": "Приклад: <code>купити редиска 5</code>",
        "plots_ok": "📐 Грядок {n} (+{bought}). −{cost}. {bal}",
        "plots_max": "Максимум ({max}).",
        "plots_need": "Наступна: {price}. У тебе {have}",
        "plots_menu": "📐 <b>Грядки</b>\nЗараз: {n}/{max}\nНаступна: {price}\nБаланс: {bal}\n\nСкільки купити:",
        "top_head": "🏆 Топ\n{rows}",
        "ready": "🌱 {who}урожай дозрів!\n{items}\nГотово: <b>{n}</b>\nНапиши <b>збір</b>.",
        "coin_win": "🪙 Орел! +{profit} · {bal}",
        "coin_lose": "🪙 Решка… −{bet} · {bal}",
        "dice_win": "🎲 Ти {you} · бот {bot} → +{profit} · {bal}",
        "dice_lose": "🎲 Ти {you} · бот {bot} → −{bet} · {bal}",
        "dice_draw": "🎲 Нічия {you}:{bot} · {bal}",
        "rps_win": "✊ {you} vs {bot} — перемога! +{profit} · {bal}",
        "rps_lose": "✊ {you} vs {bot} — поразка −{bet} · {bal}",
        "rps_draw": "✊ {you} vs {bot} — нічия · {bal}",
        "rps_bad": "Пиши: кнб камінь|ножиці|папір 50",
        "rou_win": "🎡 {res}! +{profit} · {bal}",
        "rou_lose": "🎡 {res}. −{bet} · {bal}",
        "rou_bad": "Пиши: рулетка червоне|чорне|зеро 50",
        "guess_prompt": "🔢 Число 1–5: угадай 3 50",
        "guess_win": "🎯 {n}! +{profit} · {bal}",
        "guess_lose": "🎯 Було {secret}, ти {n}. −{bet} · {bal}",
        "fish_ok": "🎣 {catch}\n💰 +{gain} · {bal}",
        "fish_miss": "🎣 Порожньо…",
        "bad_bet": "Ставка від 1",
        "nomoney": "Не вистачає. У тебе {have}",
        "busy": "Ще крутиться…",
        "lang_set": "Мова: українська",
        "err": "Помилка",
        "cmd_start": "старт",
        "cmd_help": "допомога",
        "cmd_top": "топ",
        "bot_desc": "Ферма: пиши «збір» і «посадити все».",
        "bot_short": "Ферма: збір · посадити все",
    },
}


def tr(uid_or_lang, key, **kw):
    if isinstance(uid_or_lang, int):
        lang = lang_of(uid_or_lang)
    else:
        lang = uid_or_lang if uid_or_lang in T else DEFAULT_LANG
    s = T.get(lang, T["ru"]).get(key) or T["ru"].get(key, key)
    return s.format(**kw) if kw else s


# ==================== ИГРОКИ ====================
def lang_of(uid: int) -> str:
    row = db.execute("SELECT lang FROM players WHERE user_id = ?", (uid,)).fetchone()
    return row["lang"] if row and row["lang"] in T else DEFAULT_LANG


def ensure_player(user) -> bool:
    """True если только что создан."""
    uid = user.id
    row = db.execute("SELECT user_id FROM players WHERE user_id = ?", (uid,)).fetchone()
    name = (user.full_name or user.username or str(uid))[:64]
    if row:
        db.execute("UPDATE players SET name = ? WHERE user_id = ?", (name, uid))
        db.commit()
        return False
    db.execute(
        "INSERT INTO players (user_id, name, vaimiki, plots_limit, notify, lang) VALUES (?, ?, ?, ?, 1, ?)",
        (uid, name, START_VAIMIKI, START_PLOTS, DEFAULT_LANG),
    )
    for k, n in START_SEEDS.items():
        db.execute(
            "INSERT OR IGNORE INTO inventory (user_id, crop_key, seeds, harvested) VALUES (?, ?, ?, 0)",
            (uid, k, n),
        )
    db.commit()
    return True


def get_player(uid: int):
    return db.execute("SELECT * FROM players WHERE user_id = ?", (uid,)).fetchone()


def get_inventory(uid: int) -> dict:
    rows = db.execute("SELECT * FROM inventory WHERE user_id = ?", (uid,)).fetchall()
    inv = {k: {"seeds": 0, "harvested": 0, "best_weight": 0.0} for k in CROP_ORDER}
    for r in rows:
        if r["crop_key"] in inv:
            inv[r["crop_key"]] = {
                "seeds": r["seeds"],
                "harvested": r["harvested"],
                "best_weight": r["best_weight"],
            }
    return inv


def count_plots(uid: int) -> int:
    return db.execute("SELECT COUNT(*) AS c FROM plots WHERE user_id = ?", (uid,)).fetchone()["c"]


def count_ready(uid: int) -> int:
    return db.execute(
        "SELECT COUNT(*) AS c FROM plots WHERE user_id = ? AND ready_at <= ?",
        (uid, time.time()),
    ).fetchone()["c"]


def track_chat(uid: int, chat_id: int):
    if chat_id == uid:
        return
    db.execute("INSERT OR IGNORE INTO user_chats (user_id, chat_id) VALUES (?, ?)", (uid, chat_id))
    db.commit()


# ==================== ФЕРМА ====================
def do_harvest(uid: int):
    now = time.time()
    rows = db.execute(
        "SELECT id, crop_key FROM plots WHERE user_id = ? AND ready_at <= ?",
        (uid, now),
    ).fetchall()
    if not rows:
        return None
    ids = [r["id"] for r in rows]
    keys = [r["crop_key"] for r in rows]
    per_crop, muts, best = roll_harvest(keys)
    total = 0
    lines = []
    for key, d in sorted(per_crop.items(), key=lambda x: -CROP_ORDER.index(x[0]) if x[0] in CROP_ORDER else 0):
        gain = int(d["value"])
        total += gain
        em, name = CROPS[key][1], CROP_NAMES[key].get(lang_of(uid), CROPS[key][0])
        lines.append(f"{em} {name} ×{d['amt']} → {money(gain)}")
        db.execute(
            "INSERT INTO inventory (user_id, crop_key, seeds, harvested, best_weight) VALUES (?, ?, 0, 0, 0) "
            "ON CONFLICT(user_id, crop_key) DO UPDATE SET "
            "harvested = harvested + ?, best_weight = MAX(best_weight, ?)",
            (uid, key, d["amt"], d["best_w"]),
        )
    for mk, cnt in muts.items():
        db.execute(
            "INSERT INTO mutation_log (user_id, mutation_key, count) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id, mutation_key) DO UPDATE SET count = count + ?",
            (uid, mk, cnt, cnt),
        )
    db.execute(f"DELETE FROM plots WHERE id IN ({','.join('?' * len(ids))})", ids)
    db.execute("UPDATE players SET vaimiki = vaimiki + ? WHERE user_id = ?", (total, uid))
    db.commit()
    body = "\n".join(lines[:12])
    if len(lines) > 12:
        body += f"\n…+{len(lines) - 12}"
    if muts:
        body += "\n🧬 " + ", ".join(f"{MUTATIONS[m][1]}×{c}" for m, c in muts.items())
    return total, body


def plant_seeds(uid: int, only_crop=None, limit=None) -> dict:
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
        db.execute(
            "UPDATE inventory SET seeds = seeds - ? WHERE user_id = ? AND crop_key = ?",
            (n, uid, key),
        )
        db.executemany(
            "INSERT INTO plots (user_id, crop_key, planted_at, ready_at) VALUES (?, ?, ?, ?)",
            [(uid, key, now, now + CROPS[key][3])] * n,
        )
        planted.append((key, n))
        left -= n
    db.commit()
    if not planted:
        return {"status": "noseeds"}
    return {
        "status": "ok",
        "planted": planted,
        "free_left": get_player(uid)["plots_limit"] - count_plots(uid),
    }


def buy_seeds(uid: int, key: str, n: int):
    n = max(1, n)
    cost = seed_price(key) * n
    p = get_player(uid)
    if p["vaimiki"] < cost:
        return False, cost
    db.execute("UPDATE players SET vaimiki = vaimiki - ? WHERE user_id = ? AND vaimiki >= ?", (cost, uid, cost))
    if db.execute("SELECT changes()").fetchone()[0] != 1:
        return False, cost
    db.execute(
        "INSERT INTO inventory (user_id, crop_key, seeds, harvested) VALUES (?, ?, ?, 0) "
        "ON CONFLICT(user_id, crop_key) DO UPDATE SET seeds = seeds + ?",
        (uid, key, n, n),
    )
    db.commit()
    return True, cost


def buy_plots(uid: int, amount: int = 1):
    """Купить amount грядок подряд. amount может быть большим — ограничим до лимита."""
    p = get_player(uid)
    current = p["plots_limit"]
    if current >= MAX_PLOTS_LIMIT:
        return "max", 0, 0
    can = min(amount, MAX_PLOTS_LIMIT - current)
    if can < 1:
        return "max", 0, 0
    total = 0
    for i in range(can):
        total += plot_price(current + i)
    if p["vaimiki"] < total:
        # попробуем купить сколько хватает
        total = 0
        can = 0
        for i in range(MAX_PLOTS_LIMIT - current):
            pr = plot_price(current + i)
            if p["vaimiki"] < total + pr:
                break
            total += pr
            can += 1
        if can < 1:
            return "nomoney", plot_price(current), 0
    db.execute(
        "UPDATE players SET vaimiki = vaimiki - ?, plots_limit = plots_limit + ? "
        "WHERE user_id = ? AND vaimiki >= ?",
        (total, can, uid, total),
    )
    db.commit()
    return "ok", total, can


# ==================== CALLBACK HELPERS (для мини-игр) ====================
def own_cb(data: str, user_id: int) -> str:
    return f"{data}:{user_id}"


def parse_own(c: CallbackQuery):
    raw = c.data or ""
    if ":" not in raw:
        return raw, False
    *parts, uid_s = raw.rsplit(":", 1)
    try:
        uid = int(uid_s)
    except ValueError:
        return raw, False
    return ":".join(parts), c.from_user.id == uid


async def safe_edit(c: CallbackQuery, text: str, kb: InlineKeyboardMarkup = None):
    try:
        await c.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    except TelegramBadRequest:
        pass


async def deny(c: CallbackQuery):
    await c.answer("Не твоя кнопка", show_alert=True)


def add_group_kb(bot_username: str, uid: int):
    # post_messages + delete_messages + invite_users — достаточно для уведомлений
    url = f"https://t.me/{bot_username}?startgroup=true&admin=post_messages+delete_messages+invite_users"
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(text=tr(uid, "add_chat"), url=url))
    return b.as_markup()

def main_menu_kb(uid: int, bot_username: str = None) -> InlineKeyboardMarkup:
    """Кнопки: ферма, магазин, грядки, профиль + опционально добавить в чат."""
    b = InlineKeyboardBuilder()
    b.row(
        InlineKeyboardButton(text="🌾 Ферма", callback_data=own_cb("m:farm", uid)),
        InlineKeyboardButton(text="🛒 Магазин", callback_data=own_cb("m:shop", uid)),
    )
    b.row(
        InlineKeyboardButton(text="📐 Грядки", callback_data=own_cb("m:plots", uid)),
        InlineKeyboardButton(text="👤 Профиль", callback_data=own_cb("m:bal", uid)),
    )
    b.row(InlineKeyboardButton(text="🏆 Топы", callback_data=own_cb("m:tops", uid)))
    b.row(
        InlineKeyboardButton(text="🧺 Сбор", callback_data=own_cb("m:harvest", uid)),
        InlineKeyboardButton(text="🌱 Посадить всё", callback_data=own_cb("m:plant", uid)),
    )
    b.row(InlineKeyboardButton(text="📖 Команды", callback_data=own_cb("m:help", uid)))
    if bot_username:
        url = f"https://t.me/{bot_username}?startgroup=true&admin=post_messages+delete_messages+invite_users"
        b.row(InlineKeyboardButton(text=tr(uid, "add_chat"), url=url))
    return b.as_markup()


def farm_kb(uid: int) -> InlineKeyboardMarkup:
    ready = count_ready(uid)
    harv = f"🧺 Сбор ({ready})" if ready else "🧺 Сбор"
    b = InlineKeyboardBuilder()
    b.row(
        InlineKeyboardButton(text=harv, callback_data=own_cb("m:harvest", uid)),
        InlineKeyboardButton(text="🌱 Посадить всё", callback_data=own_cb("m:plant", uid)),
    )
    b.row(
        InlineKeyboardButton(text="🛒 Магазин", callback_data=own_cb("m:shop", uid)),
        InlineKeyboardButton(text="📐 Грядки", callback_data=own_cb("m:plots", uid)),
    )
    b.row(
        InlineKeyboardButton(text="👤 Профиль", callback_data=own_cb("m:bal", uid)),
        InlineKeyboardButton(text="🏆 Топы", callback_data=own_cb("m:tops", uid)),
    )
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data=own_cb("m:home", uid)))
    return b.as_markup()



# ==================== DISPATCHER ====================
dp = Dispatcher(storage=MemoryStorage())
_bot_username = None
busy_games = set()

GARDEN_ON = False
CASINO_ON = False

try:
    from garden_game import setup as setup_garden, setup_casino
    if setup_garden:
        setup_garden(
            dp,
            db=db,
            get_player=get_player,
            lang_of=lang_of,
            own_cb=own_cb,
            parse_own=parse_own,
            safe_edit=safe_edit,
            money=money,
            deny=deny,
        )
        GARDEN_ON = True
    if setup_casino:
        setup_casino(
            dp,
            db=db,
            get_player=get_player,
            ensure_player=ensure_player,
            lang_of=lang_of,
            own_cb=own_cb,
            parse_own=parse_own,
            safe_edit=safe_edit,
            money=money,
            deny=deny,
        )
        CASINO_ON = True
except Exception:
    logging.exception("Мини-игры garden_game не подключены")


# ==================== ПАРСЕР ТЕКСТА ====================
HARVEST = {"сбор", "собрать", "собери", "збір", "зібрати", "збери", "harvest", "collect"}
PLANT = {"посадить", "посади", "посадка", "сажай", "посадити", "саджай", "plant", "sow"}
ALL = {"все", "всё", "усе", "all"}
BAL = {"баланс", "я", "профиль", "balance", "me", "profile"}
SHOP = {"магазин", "shop", "магаз"}
BUY = {"купить", "купи", "buy"}
PLOTS = {"грядки", "грядка", "plots", "plot"}
TOP = {"топ", "top", "лидеры"}
FISH = {"рыбалка", "рыбачить", "fish", "fishing", "вудка"}
GARDEN_WORDS = {"вредители", "вредитель", "pests", "garden", "шкідники", "шкідник"}
HELP = {"помощь", "help", "хелп", "?"}
LANG = {"lang", "язык", "мова"}


def _norm(t: str) -> str:
    return (t or "").strip().lower().replace("ё", "е")


def parse_cmd(text: str):
    """Вернёт dict с action или None."""
    words = [w.strip(".,!?:;") for w in _norm(text).split() if w.strip(".,!?:;")]
    if not words:
        return None
    # /shop@BotName → shop; убрать @упоминание бота
    w0 = words[0].split("@", 1)[0]
    if w0.startswith("/"):
        w0 = w0[1:]

    if w0 in HARVEST and len(words) == 1:
        return {"a": "harvest"}
    if w0 in BAL and len(words) == 1:
        return {"a": "bal"}
    if w0 in SHOP and len(words) == 1:
        return {"a": "shop"}
    if w0 in PLOTS:
        n = 1
        if len(words) >= 2:
            if words[1].isdigit():
                n = max(1, int(words[1]))
            elif words[1] in ALL:
                n = "all"
        return {"a": "plots", "n": n}
    if w0 in TOP and len(words) == 1:
        return {"a": "top"}
    if w0 in HELP:
        return {"a": "help"}
    if w0 in LANG and len(words) >= 2:
        return {"a": "lang", "code": words[1][:2]}

    if w0 in PLANT:
        if len(words) == 1 or (len(words) == 2 and words[1] in ALL):
            return {"a": "plant", "crop": None, "n": None}
        crop = None
        n = None
        for w in words[1:]:
            if w.isdigit():
                n = int(w)
            elif w in ALL:
                n = None
            elif w in NAME_TO_KEY:
                crop = NAME_TO_KEY[w]
        return {"a": "plant", "crop": crop, "n": n}

    if w0 in BUY and len(words) >= 2:
        crop = None
        n = 1
        for w in words[1:]:
            if w.isdigit():
                n = int(w)
            elif w in NAME_TO_KEY:
                crop = NAME_TO_KEY[w]
        if crop:
            return {"a": "buy", "crop": crop, "n": n}
        return {"a": "buy_bad"}

    if w0 in FISH and len(words) == 1:
        return {"a": "fish"}
    if w0 in GARDEN_WORDS and len(words) == 1:
        return {"a": "garden"}

    return None


async def reply(message: Message, text: str, kb=None):
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


def status_line(uid: int) -> str:
    p = get_player(uid)
    used = count_plots(uid)
    ready = count_ready(uid)
    return tr(
        uid,
        "start",
        coins=money(p["vaimiki"]),
        plots=used,
        limit=p["plots_limit"],
        ready=ready,
    )


def seeds_summary(uid: int) -> str:
    inv = get_inventory(uid)
    parts = []
    for k in CROP_ORDER:
        n = inv[k]["seeds"]
        if n:
            parts.append(f"{CROPS[k][1]}{n}")
        if len(parts) >= 15:
            break
    return " ".join(parts) if parts else "—"



SHOP_PER_PAGE = 10
SHOP_PAGES = max(1, (len(CROP_ORDER) + SHOP_PER_PAGE - 1) // SHOP_PER_PAGE)


def amount_options(max_a: int) -> list:
    opts = [a for a in (1, 5, 10, 25, 100) if a <= max_a]
    if max_a > 1 and max_a not in opts:
        opts.append(max_a)
    return opts


def shop_default_page(coins: int) -> int:
    idx = 0
    for i, key in enumerate(CROP_ORDER):
        if seed_price(key) <= coins:
            idx = i
        else:
            break
    return idx // SHOP_PER_PAGE


def shop_view(uid: int, page: int = 0, note: str = ""):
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
        em = CROPS[key][1]
        name = CROP_NAMES[key].get(lang_of(uid), CROPS[key][0])
        lock = "" if coins >= price else " 🔒"
        idx = CROP_ORDER.index(key)
        b.row(InlineKeyboardButton(
            text=f"{em} {name} — {fmt_num(price)}{lock}",
            callback_data=own_cb(f"m:buy:{idx}", uid),
        ))
    nav = []
    if page > 1:
        nav.append(InlineKeyboardButton(text="⏮", callback_data=own_cb("m:shop:0", uid)))
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=own_cb(f"m:shop:{page - 1}", uid)))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{SHOP_PAGES}", callback_data=own_cb("m:x", uid)))
    if page < SHOP_PAGES - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=own_cb(f"m:shop:{page + 1}", uid)))
    if page < SHOP_PAGES - 2:
        nav.append(InlineKeyboardButton(text="⏭", callback_data=own_cb(f"m:shop:{SHOP_PAGES - 1}", uid)))
    b.row(*nav)
    b.row(
        InlineKeyboardButton(text="📐 Грядки", callback_data=own_cb("m:plots", uid)),
        InlineKeyboardButton(text="◀️ Меню", callback_data=own_cb("m:home", uid)),
    )
    return text, b.as_markup()


def seed_view(uid: int, crop: str, note: str = ""):
    _, _, value, grow, ymin, ymax = CROPS[crop]
    idx = CROP_ORDER.index(crop)
    p = get_player(uid)
    seeds = get_inventory(uid)[crop]["seeds"]
    price = seed_price(crop)
    can = min(p["vaimiki"] // price, 1000) if price else 0
    em = CROPS[crop][1]
    name = CROP_NAMES[crop].get(lang_of(uid), CROPS[crop][0])
    lines = [f"{em} <b>{name}</b> — №{idx + 1} из {len(CROP_ORDER)}"]
    if note:
        lines.append(note)
    grow_m = max(1, grow // 60)
    lines += [
        f"Семя <b>{money(price)}</b> · у тебя {money(p['vaimiki'])}",
        f"⏳ {grow_m} мин · урожай {ymin}–{ymax} шт · плод ≈ {money(value)}",
    ]
    if can < 1:
        lines.append(f"Не хватает {money(max(0, price - p['vaimiki']))}")
    else:
        lines.append("Сколько купить?")
    b = InlineKeyboardBuilder()
    for a in amount_options(can):
        label = f"Макс ({a})" if (a == can and can > 1) else str(a)
        b.add(InlineKeyboardButton(text=label, callback_data=own_cb(f"m:buyok:{idx}:{a}", uid)))
    b.adjust(4)
    if seeds > 0:
        b.row(InlineKeyboardButton(
            text=f"🌱 Посадить (семян: {seeds})",
            callback_data=own_cb(f"m:pc:{idx}", uid),
        ))
    b.row(InlineKeyboardButton(
        text="◀️ К списку",
        callback_data=own_cb(f"m:shop:{idx // SHOP_PER_PAGE}", uid),
    ))
    return "\n".join(lines), b.as_markup()


# совместимость со старыми вызовами
def shop_list(uid: int, page=0, per=10) -> str:
    page = max(0, min(page, SHOP_PAGES - 1))
    start = page * SHOP_PER_PAGE
    end = min(start + SHOP_PER_PAGE, len(CROP_ORDER))
    return tr(uid, "shop_head", coins=money(get_player(uid)["vaimiki"]), a=start + 1, b=end, n=len(CROP_ORDER))


def shop_kb(uid: int, page=0, per=10) -> InlineKeyboardMarkup:
    return shop_view(uid, page)[1]


def tops_kb(uid: int, scope: str = "g", group: bool = False) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    if group:
        b.row(
            InlineKeyboardButton(
                text=("✅ " if scope == "c" else "") + "💬 Топ чата",
                callback_data=own_cb("m:tops:c", uid),
            ),
            InlineKeyboardButton(
                text=("✅ " if scope == "g" else "") + "🌍 Общий топ",
                callback_data=own_cb("m:tops:g", uid),
            ),
        )
    else:
        b.row(InlineKeyboardButton(text="🌍 Общий топ", callback_data=own_cb("m:tops:g", uid)))
    b.row(InlineKeyboardButton(text="🏠 Меню", callback_data=own_cb("m:home", uid)))
    return b.as_markup()


def top_money_rows(scope: str, chat_id: int):
    if scope == "c":
        return db.execute(
            "SELECT p.name, p.vaimiki AS v FROM players p "
            "WHERE p.user_id IN (SELECT user_id FROM user_chats WHERE chat_id = ?) "
            "ORDER BY p.vaimiki DESC LIMIT 10",
            (chat_id,),
        ).fetchall()
    return db.execute(
        "SELECT name, vaimiki AS v FROM players ORDER BY vaimiki DESC LIMIT 10"
    ).fetchall()


def tops_text(uid: int, scope: str, chat) -> str:
    chat_id = chat.id
    group = getattr(chat, "type", "private") != "private"
    if scope == "c" and not group:
        scope = "g"
    rows = top_money_rows(scope, chat_id)
    title = "💬 <b>Топ чата</b>" if scope == "c" else "🌍 <b>Общий топ</b>"
    if scope == "c":
        title += f"\n{esc(getattr(chat, 'title', None) or 'чат')}"
    lines = [title, ""]
    if not rows:
        lines.append("Пока пусто. Напиши «сбор» в этом чате — и ты в топе.")
    else:
        for i, r in enumerate(rows, 1):
            lines.append(f"{i}. {esc(r['name'])} — {money(r['v'])}")
    return "\n".join(lines)


# ==================== HANDLERS ====================
@dp.message(CommandStart())
async def cmd_start(message: Message, bot: Bot):
    ensure_player(message.from_user)
    uid = message.from_user.id
    track_chat(uid, message.chat.id)
    global _bot_username
    if not _bot_username:
        me = await bot.get_me()
        _bot_username = me.username
    kb = main_menu_kb(uid, _bot_username)
    await reply(message, status_line(uid), kb)


@dp.message(Command("help"))
async def cmd_help(message: Message):
    ensure_player(message.from_user)
    await reply(message, tr(message.from_user.id, "help"))


@dp.message(Command("top", "tops", "топ"))
async def cmd_top(message: Message):
    ensure_player(message.from_user)
    uid = message.from_user.id
    track_chat(uid, message.chat.id)
    group = message.chat.type != "private"
    scope = "c" if group else "g"
    await reply(message, tops_text(uid, scope, message.chat), tops_kb(uid, scope, group))



@dp.message(Command("stats", "стата", "стат"))
async def cmd_stats(message: Message):
    """Глобальная статистика сервера."""
    ensure_player(message.from_user)
    n_p = db.execute("SELECT COUNT(*) FROM players").fetchone()[0]
    n_plots = db.execute("SELECT COUNT(*) FROM plots").fetchone()[0]
    total_v = db.execute("SELECT COALESCE(SUM(vaimiki),0) FROM players").fetchone()[0]
    seeds = db.execute("SELECT COALESCE(SUM(seeds),0) FROM inventory").fetchone()[0]
    n_chats = db.execute("SELECT COUNT(DISTINCT chat_id) FROM user_chats").fetchone()[0]
    top = db.execute(
        "SELECT name, vaimiki FROM players ORDER BY vaimiki DESC LIMIT 5"
    ).fetchall()
    top_lines = [f"{i}. {esc(r['name'])} — {money(r['vaimiki'])}" for i, r in enumerate(top, 1)]
    top_s = chr(10).join(top_lines) or "—"
    text = (
        f"📊 <b>Статистика</b>{chr(10)}"
        f"Игроков: <b>{n_p}</b>{chr(10)}"
        f"Грядок в земле: <b>{n_plots}</b>{chr(10)}"
        f"Семян в инвентарях: <b>{seeds}</b>{chr(10)}"
        f"Чатов: <b>{n_chats}</b>{chr(10)}"
        f"Сумма балансов: <b>{money(total_v)}</b>{chr(10)}{chr(10)}"
        f"Топ-5:{chr(10)}{top_s}"
    )
    await reply(message, text)


@dp.message(Command("lang"))
async def cmd_lang(message: Message, command: CommandObject):
    ensure_player(message.from_user)
    uid = message.from_user.id
    code = (command.args or "").strip().lower()[:2]
    if code not in T:
        await reply(message, "ru / en / uk")
        return
    db.execute("UPDATE players SET lang = ? WHERE user_id = ?", (code, uid))
    db.commit()
    await reply(message, tr(uid, "lang_set"))


@dp.message(Command("farm", "f", "ферма"))
async def cmd_farm(message: Message):
    """Статус фермы + кнопки."""
    ensure_player(message.from_user)
    uid = message.from_user.id
    track_chat(uid, message.chat.id)
    p = get_player(uid)
    used = count_plots(uid)
    ready = count_ready(uid)
    text = tr(
        uid, "bal",
        coins=money(p["vaimiki"]),
        used=used,
        limit=p["plots_limit"],
        free=p["plots_limit"] - used,
        ready=ready,
        seeds=seeds_summary(uid),
    )
    await reply(message, text, farm_kb(uid))


@dp.message(Command("balance", "bal", "б", "профиль"))
async def cmd_balance(message: Message):
    ensure_player(message.from_user)
    uid = message.from_user.id
    p = get_player(uid)
    used = count_plots(uid)
    await reply(
        message,
        tr(
            uid, "bal",
            coins=money(p["vaimiki"]),
            used=used,
            limit=p["plots_limit"],
            free=p["plots_limit"] - used,
            ready=count_ready(uid),
            seeds=seeds_summary(uid),
        ),
        farm_kb(uid),
    )


@dp.message(Command("shop", "s", "магазин"))
async def cmd_shop(message: Message):
    ensure_player(message.from_user)
    uid = message.from_user.id
    track_chat(uid, message.chat.id)
    page = shop_default_page(get_player(uid)["vaimiki"])
    text, kb = shop_view(uid, page)
    await reply(message, text, kb)


@dp.message(Command("plots", "грядки"))
async def cmd_plots(message: Message):
    """Меню покупки грядок или купить по аргументу."""
    ensure_player(message.from_user)
    uid = message.from_user.id
    parts = (message.text or "").split()
    n = 1
    if len(parts) >= 2 and parts[1].isdigit():
        n = max(1, int(parts[1]))
    if n == 1 and len(parts) < 2:
        # показать меню пачек
        p = get_player(uid)
        price = plot_price(p["plots_limit"])
        text = tr(uid, "plots_menu", n=p["plots_limit"], max=MAX_PLOTS_LIMIT,
                  price=money(price), bal=money(p["vaimiki"]))
        b = InlineKeyboardBuilder()
        for pack in (1, 5, 10, 25, 50):
            b.add(InlineKeyboardButton(text=f"+{pack}", callback_data=own_cb(f"m:buyplots:{pack}", uid)))
        b.adjust(5)
        b.row(InlineKeyboardButton(text="◀️ Назад", callback_data=own_cb("m:farm", uid)))
        await reply(message, text, b.as_markup())
        return
    st, price, bought = buy_plots(uid, n)
    if st == "max":
        await reply(message, tr(uid, "plots_max", max=MAX_PLOTS_LIMIT))
    elif st == "nomoney":
        await reply(message, tr(uid, "plots_need", price=money(price), have=money(get_player(uid)["vaimiki"])))
    else:
        p = get_player(uid)
        await reply(message, tr(uid, "plots_ok", n=p["plots_limit"], bought=bought, cost=money(price), bal=money(p["vaimiki"])))


@dp.message(Command("harvest", "сбор", "собрать"))
async def cmd_harvest(message: Message):
    ensure_player(message.from_user)
    uid = message.from_user.id
    track_chat(uid, message.chat.id)
    res = do_harvest(uid)
    if res is None:
        await reply(message, tr(uid, "harvest_empty"))
    else:
        gain, body = res
        await reply(
            message,
            tr(uid, "harvest_ok", body=body, gain=money(gain), bal=money(get_player(uid)["vaimiki"])),
        )


@dp.message(Command("plant", "посадить"))
async def cmd_plant(message: Message, command: CommandObject):
    """ /plant  |  /plant all  |  /plant radish 5 """
    ensure_player(message.from_user)
    uid = message.from_user.id
    track_chat(uid, message.chat.id)
    args = (command.args or "").strip().lower().replace("ё", "е").split()
    crop, n = None, None
    for w in args:
        if w in ALL or w == "all":
            n = None
        elif w.isdigit():
            n = int(w)
        elif w in NAME_TO_KEY:
            crop = NAME_TO_KEY[w]
    res = plant_seeds(uid, crop, n)
    if res["status"] == "nofree":
        await reply(message, tr(uid, "plant_nofree"))
    elif res["status"] == "noseeds":
        await reply(message, tr(uid, "plant_noseeds"))
    else:
        parts = [f"{CROPS[k][1]}×{n}" for k, n in res["planted"]]
        await reply(message, tr(uid, "plant_ok", body=" ".join(parts), free=res["free_left"]))



async def _charge(uid: int, bet) -> tuple:
    """Списать ставку. bet int или 'all'. -> (ok, bet_int, err_text_or_None)"""
    p = get_player(uid)
    if bet == "all":
        bet = p["vaimiki"]
    bet = int(bet)
    if bet < 1:
        return False, 0, tr(uid, "bad_bet")
    if bet > p["vaimiki"]:
        return False, 0, tr(uid, "nomoney", have=money(p["vaimiki"]))
    cur = db.execute(
        "UPDATE players SET vaimiki = vaimiki - ? WHERE user_id = ? AND vaimiki >= ?",
        (bet, uid, bet),
    )
    db.commit()
    if cur.rowcount != 1:
        return False, 0, tr(uid, "nomoney", have=money(get_player(uid)["vaimiki"]))
    return True, bet, None


def _pay(uid: int, amount: int):
    db.execute("UPDATE players SET vaimiki = vaimiki + ? WHERE user_id = ?", (amount, uid))
    db.commit()


async def play_simple(message: Message, kind: str, bet):
    """монетка / кубик — без потолка ставки."""
    user = message.from_user
    uid = user.id
    ensure_player(user)
    if uid in busy_games:
        return await reply(message, tr(uid, "busy"))
    busy_games.add(uid)
    try:
        ok, bet, err = await _charge(uid, bet)
        if not ok:
            return await reply(message, err)
        if kind == "coin":
            win = random.random() < 0.5
            if win:
                profit = int(bet * 0.95)
                _pay(uid, bet + profit)
                bal = money(get_player(uid)["vaimiki"])
                await reply(message, tr(uid, "coin_win", profit=money(profit), bet=money(bet), bal=bal))
            else:
                bal = money(get_player(uid)["vaimiki"])
                await reply(message, tr(uid, "coin_lose", bet=money(bet), bal=bal))
        else:
            # Настоящий кубик-стикер Telegram 🎲 (value 1..6)
            try:
                dice_msg = await message.answer_dice(emoji="🎲")
                you = dice_msg.dice.value
            except Exception:
                you = random.randint(1, 6)
            await asyncio.sleep(3.2)  # анимация кубика
            bot_r = random.randint(1, 6)
            if you > bot_r:
                profit = int(bet * 0.9)
                _pay(uid, bet + profit)
                bal = money(get_player(uid)["vaimiki"])
                await reply(message, tr(uid, "dice_win", you=you, bot=bot_r, profit=money(profit), bal=bal))
            elif you < bot_r:
                bal = money(get_player(uid)["vaimiki"])
                await reply(message, tr(uid, "dice_lose", you=you, bot=bot_r, bet=money(bet), bal=bal))
            else:
                _pay(uid, bet)
                bal = money(get_player(uid)["vaimiki"])
                await reply(message, tr(uid, "dice_draw", you=you, bot=bot_r, bal=bal))
    finally:
        busy_games.discard(uid)


_RPS_NAMES = {"rock": "камень", "scissors": "ножницы", "paper": "бумага"}
_RPS_BEATS = {"rock": "scissors", "scissors": "paper", "paper": "rock"}


async def play_rps(message: Message, move, bet):
    uid = message.from_user.id
    ensure_player(message.from_user)
    if not move:
        return await reply(message, tr(uid, "rps_bad"))
    if uid in busy_games:
        return await reply(message, tr(uid, "busy"))
    busy_games.add(uid)
    try:
        ok, bet, err = await _charge(uid, bet)
        if not ok:
            return await reply(message, err)
        bot_m = random.choice(["rock", "scissors", "paper"])
        you_n, bot_n = _RPS_NAMES[move], _RPS_NAMES[bot_m]
        if move == bot_m:
            _pay(uid, bet)
            await reply(message, tr(uid, "rps_draw", you=you_n, bot=bot_n, bal=money(get_player(uid)["vaimiki"])))
        elif _RPS_BEATS[move] == bot_m:
            profit = int(bet * 0.95)
            _pay(uid, bet + profit)
            await reply(message, tr(uid, "rps_win", you=you_n, bot=bot_n, profit=money(profit), bal=money(get_player(uid)["vaimiki"])))
        else:
            await reply(message, tr(uid, "rps_lose", you=you_n, bot=bot_n, bet=money(bet), bal=money(get_player(uid)["vaimiki"])))
    finally:
        busy_games.discard(uid)


async def play_rou(message: Message, color, bet):
    uid = message.from_user.id
    ensure_player(message.from_user)
    if color not in ("red", "black", "zero"):
        return await reply(message, tr(uid, "rou_bad"))
    if uid in busy_games:
        return await reply(message, tr(uid, "busy"))
    busy_games.add(uid)
    try:
        ok, bet, err = await _charge(uid, bet)
        if not ok:
            return await reply(message, err)
        # 0..36; 0 = zero; odd red-ish simple: even black, odd red except 0
        n = random.randint(0, 36)
        if n == 0:
            res, landed = "зеро 0", "zero"
        elif n % 2 == 1:
            res, landed = f"красное {n}", "red"
        else:
            res, landed = f"чёрное {n}", "black"
        if landed == color:
            mult = 14 if color == "zero" else 2
            profit = bet * (mult - 1)
            _pay(uid, bet + profit)
            await reply(message, tr(uid, "rou_win", res=res, profit=money(profit), bal=money(get_player(uid)["vaimiki"])))
        else:
            await reply(message, tr(uid, "rou_lose", res=res, bet=money(bet), bal=money(get_player(uid)["vaimiki"])))
    finally:
        busy_games.discard(uid)


async def play_guess(message: Message, num, bet):
    uid = message.from_user.id
    ensure_player(message.from_user)
    if num is None or not (1 <= num <= 5):
        return await reply(message, tr(uid, "guess_prompt"))
    if uid in busy_games:
        return await reply(message, tr(uid, "busy"))
    busy_games.add(uid)
    try:
        ok, bet, err = await _charge(uid, bet)
        if not ok:
            return await reply(message, err)
        secret = random.randint(1, 5)
        if num == secret:
            profit = bet * 3  # stake returned + 3x = ×4 total
            _pay(uid, bet + profit)
            await reply(message, tr(uid, "guess_win", n=num, profit=money(profit), bal=money(get_player(uid)["vaimiki"])))
        else:
            await reply(message, tr(uid, "guess_lose", secret=secret, n=num, bet=money(bet), bal=money(get_player(uid)["vaimiki"])))
    finally:
        busy_games.discard(uid)


_FISH_CATCHES = [
    (0.35, None, 0),
    (0.25, "🐟 Рыбка", 8),
    (0.18, "🐠 Яркая рыба", 20),
    (0.12, "🐡 Ёж-рыба", 45),
    (0.07, "🦈 Акула?!", 120),
    (0.03, "👑 Золотой карп", 400),
]


async def play_fish(message: Message):
    uid = message.from_user.id
    ensure_player(message.from_user)
    r = random.random()
    acc = 0.0
    catch, gain = None, 0
    for p, name, g in _FISH_CATCHES:
        acc += p
        if r < acc:
            catch, gain = name, g
            break
    if not catch:
        return await reply(message, tr(uid, "fish_miss"))
    # scale with plots a bit
    base = max(1, get_player(uid)["plots_limit"] // 10)
    gain = gain * base
    _pay(uid, gain)
    await reply(message, tr(uid, "fish_ok", catch=catch, gain=money(gain), bal=money(get_player(uid)["vaimiki"])))




@dp.callback_query(F.data.startswith("m:"))
async def cb_menu(c: CallbackQuery):
    payload, ok = parse_own(c)
    if not ok:
        return await deny(c)
    uid = c.from_user.id
    ensure_player(c.from_user)
    action = payload.split(":")[1] if ":" in payload else payload

    if action == "home":
        await safe_edit(c, status_line(uid), main_menu_kb(uid, _bot_username))
        return await c.answer()
    if action == "help":
        await safe_edit(c, tr(uid, "help"), main_menu_kb(uid, _bot_username))
        return await c.answer()
    if action == "farm" or action == "bal":
        p = get_player(uid)
        used = count_plots(uid)
        text = tr(
            uid, "bal",
            coins=money(p["vaimiki"]),
            used=used,
            limit=p["plots_limit"],
            free=p["plots_limit"] - used,
            ready=count_ready(uid),
            seeds=seeds_summary(uid),
        )
        await safe_edit(c, text, farm_kb(uid))
        return await c.answer()
    if action == "x":
        return await c.answer()
    if action == "shop":
        parts = payload.split(":")
        page = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else shop_default_page(get_player(uid)["vaimiki"])
        text, kb = shop_view(uid, page)
        await safe_edit(c, text, kb)
        return await c.answer()
    if action == "buy":
        parts = payload.split(":")
        try:
            crop = CROP_ORDER[int(parts[2])]
        except (IndexError, ValueError):
            return await c.answer("Нет такой культуры", show_alert=True)
        text, kb = seed_view(uid, crop)
        await safe_edit(c, text, kb)
        return await c.answer()
    if action == "buyok":
        parts = payload.split(":")
        try:
            crop = CROP_ORDER[int(parts[2])]
            n = int(parts[3]) if len(parts) > 3 else 1
        except (IndexError, ValueError):
            return await c.answer("Ошибка", show_alert=True)
        if n < 1:
            return await c.answer("Ошибка", show_alert=True)
        ok, cost = buy_seeds(uid, crop, n)
        if not ok:
            return await c.answer(
                tr(uid, "buy_nomoney", need=money(cost), have=money(get_player(uid)["vaimiki"])),
                show_alert=True,
            )
        em, name = CROPS[crop][1], CROP_NAMES[crop].get(lang_of(uid), CROPS[crop][0])
        await c.answer(f"+{n} {em} {name} за {fmt_num(cost)}!", show_alert=False)
        note = f"✅ Куплено: {n} шт за {money(cost)}"
        text, kb = seed_view(uid, crop, note=note)
        await safe_edit(c, text, kb)
        return
    if action == "pc":
        # посадить эту культуру со всех семян
        parts = payload.split(":")
        try:
            crop = CROP_ORDER[int(parts[2])]
        except (IndexError, ValueError):
            return await c.answer("Ошибка", show_alert=True)
        res = plant_seeds(uid, crop, None)
        if res["status"] == "nofree":
            return await c.answer(tr(uid, "plant_nofree"), show_alert=True)
        if res["status"] == "noseeds":
            return await c.answer(tr(uid, "plant_noseeds"), show_alert=True)
        parts_p = [f"{CROPS[k][1]}×{n}" for k, n in res["planted"]]
        await c.answer("Посажено: " + " ".join(parts_p), show_alert=True)
        text, kb = seed_view(uid, crop)
        await safe_edit(c, text, kb)
        return
    if action == "tops":
        parts = payload.split(":")
        group = c.message.chat.type != "private"
        scope = parts[2] if len(parts) > 2 and parts[2] in ("c", "g") else ("c" if group else "g")
        if scope == "c" and not group:
            scope = "g"
        await safe_edit(c, tops_text(uid, scope, c.message.chat), tops_kb(uid, scope, group))
        return await c.answer()
    if action == "plots":
        p = get_player(uid)
        price = plot_price(p["plots_limit"])
        text = tr(uid, "plots_menu", n=p["plots_limit"], max=MAX_PLOTS_LIMIT,
                  price=money(price), bal=money(p["vaimiki"]))
        b = InlineKeyboardBuilder()
        for pack in (1, 5, 10, 25, 50):
            b.add(InlineKeyboardButton(text=f"+{pack}", callback_data=own_cb(f"m:buyplots:{pack}", uid)))
        b.adjust(5)
        b.row(InlineKeyboardButton(text="◀️ Назад", callback_data=own_cb("m:farm", uid)))
        await safe_edit(c, text, b.as_markup())
        return await c.answer()
    if action == "buyplots":
        parts = payload.split(":")
        try:
            n = int(parts[2]) if len(parts) > 2 else 1
        except (IndexError, ValueError):
            return await c.answer("Ошибка", show_alert=True)
        n = max(1, min(n, 100))
        st, price, bought = buy_plots(uid, n)
        if st == "max":
            await c.answer(tr(uid, "plots_max", max=MAX_PLOTS_LIMIT), show_alert=True)
        elif st == "nomoney":
            await c.answer(
                tr(uid, "plots_need", price=money(price), have=money(get_player(uid)["vaimiki"])),
                show_alert=True,
            )
        else:
            p = get_player(uid)
            await c.answer(
                tr(uid, "plots_ok", n=p["plots_limit"], bought=bought, cost=money(price), bal=money(p["vaimiki"])),
                show_alert=True,
            )
            # обновить меню
            price2 = plot_price(p["plots_limit"])
            text = tr(uid, "plots_menu", n=p["plots_limit"], max=MAX_PLOTS_LIMIT,
                      price=money(price2), bal=money(p["vaimiki"]))
            b = InlineKeyboardBuilder()
            for pack in (1, 5, 10, 25, 50):
                b.add(InlineKeyboardButton(text=f"+{pack}", callback_data=own_cb(f"m:buyplots:{pack}", uid)))
            b.adjust(5)
            b.row(InlineKeyboardButton(text="◀️ Назад", callback_data=own_cb("m:farm", uid)))
            await safe_edit(c, text, b.as_markup())
        return
    if action == "harvest":
        res = do_harvest(uid)
        if res is None:
            await c.answer(tr(uid, "harvest_empty"), show_alert=True)
        else:
            gain, body = res
            text = tr(uid, "harvest_ok", body=body, gain=money(gain), bal=money(get_player(uid)["vaimiki"]))
            await safe_edit(c, text, farm_kb(uid))
            await c.answer()
        return
    if action == "plant":
        res = plant_seeds(uid, None, None)
        if res["status"] == "nofree":
            await c.answer(tr(uid, "plant_nofree"), show_alert=True)
        elif res["status"] == "noseeds":
            await c.answer(tr(uid, "plant_noseeds"), show_alert=True)
        else:
            parts = [f"{CROPS[k][1]}×{n}" for k, n in res["planted"]]
            text = tr(uid, "plant_ok", body=" ".join(parts), free=res["free_left"])
            await safe_edit(c, text, farm_kb(uid))
            await c.answer()
        return
    await c.answer()


@dp.message(F.text)
async def on_text(message: Message):
    if not message.from_user or message.from_user.is_bot:
        return
    text = message.text or ""
    low = text.strip().lower()
    # админ-вход, /команды и всё, что не распознали — пусть ловят другие хендлеры (админка, FSM)
    if text.startswith("/"):
        raise SkipHandler()
    if low.startswith(("stm", "admin")):
        raise SkipHandler()
    # если пользователь в админ-сессии — не мешаем вводу (рассылка, ID игрока и т.д.)
    try:
        import admin_panel as _ap_mod
        if message.from_user.id in getattr(_ap_mod, "_sessions", set()):
            raise SkipHandler()
    except SkipHandler:
        raise
    except Exception:
        pass
    cmd = parse_cmd(text)
    if cmd is None:
        raise SkipHandler()
    ensure_player(message.from_user)
    uid = message.from_user.id
    track_chat(uid, message.chat.id)
    a = cmd["a"]

    if a == "harvest":
        res = do_harvest(uid)
        if res is None:
            await reply(message, tr(uid, "harvest_empty"))
        else:
            gain, body = res
            await reply(
                message,
                tr(uid, "harvest_ok", body=body, gain=money(gain), bal=money(get_player(uid)["vaimiki"])),
            )
        return

    if a == "plant":
        res = plant_seeds(uid, cmd.get("crop"), cmd.get("n"))
        if res["status"] == "nofree":
            await reply(message, tr(uid, "plant_nofree"))
        elif res["status"] == "noseeds":
            await reply(message, tr(uid, "plant_noseeds"))
        else:
            parts = []
            for k, n in res["planted"]:
                parts.append(f"{CROPS[k][1]}×{n}")
            await reply(
                message,
                tr(uid, "plant_ok", body=" ".join(parts), free=res["free_left"]),
            )
        return

    if a == "bal":
        p = get_player(uid)
        used = count_plots(uid)
        await reply(
            message,
            tr(
                uid,
                "bal",
                coins=money(p["vaimiki"]),
                used=used,
                limit=p["plots_limit"],
                free=p["plots_limit"] - used,
                ready=count_ready(uid),
                seeds=seeds_summary(uid),
            ),
        )
        return

    if a == "shop":
        page = shop_default_page(get_player(uid)["vaimiki"])
        text, kb = shop_view(uid, page)
        await reply(message, text, kb)
        return

    if a == "buy_bad":
        await reply(message, tr(uid, "buy_bad"))
        return

    if a == "buy":
        ok, cost = buy_seeds(uid, cmd["crop"], cmd["n"])
        k = cmd["crop"]
        if not ok:
            await reply(
                message,
                tr(uid, "buy_nomoney", need=money(cost), have=money(get_player(uid)["vaimiki"])),
            )
        else:
            await reply(
                message,
                tr(
                    uid,
                    "buy_ok",
                    n=cmd["n"],
                    em=CROPS[k][1],
                    name=CROP_NAMES[k].get(lang_of(uid), CROPS[k][0]),
                    cost=money(cost),
                    bal=money(get_player(uid)["vaimiki"]),
                ),
            )
        return

    if a == "plots":
        n = cmd.get("n", 1)
        if n == 1:
            # меню пачек
            p = get_player(uid)
            price = plot_price(p["plots_limit"])
            text = tr(uid, "plots_menu", n=p["plots_limit"], max=MAX_PLOTS_LIMIT,
                      price=money(price), bal=money(p["vaimiki"]))
            b = InlineKeyboardBuilder()
            for pack in (1, 5, 10, 25, 50):
                b.add(InlineKeyboardButton(text=f"+{pack}", callback_data=own_cb(f"m:buyplots:{pack}", uid)))
            b.adjust(5)
            b.row(InlineKeyboardButton(text="◀️ Назад", callback_data=own_cb("m:farm", uid)))
            await reply(message, text, b.as_markup())
            return
        if n == "all":
            p = get_player(uid)
            n = MAX_PLOTS_LIMIT - p["plots_limit"]
        if not isinstance(n, int) or n < 1:
            n = 1
        st, price, bought = buy_plots(uid, n)
        if st == "max":
            await reply(message, tr(uid, "plots_max", max=MAX_PLOTS_LIMIT))
        elif st == "nomoney":
            await reply(
                message,
                tr(uid, "plots_need", price=money(price), have=money(get_player(uid)["vaimiki"])),
            )
        else:
            p = get_player(uid)
            await reply(
                message,
                tr(uid, "plots_ok", n=p["plots_limit"], bought=bought, cost=money(price), bal=money(p["vaimiki"])),
            )
        return

    if a == "top":
        group = message.chat.type != "private"
        scope = "c" if group else "g"
        await reply(message, tops_text(uid, scope, message.chat), tops_kb(uid, scope, group))
        return

    if a == "help":
        await reply(message, tr(uid, "help"))
        return

    if a == "lang":
        code = cmd["code"]
        if code in T:
            db.execute("UPDATE players SET lang = ? WHERE user_id = ?", (code, uid))
            db.commit()
            await reply(message, tr(uid, "lang_set"))
        return

    if a == "fish":
        await play_fish(message)
        return


# ==================== УВЕДОМЛЕНИЯ ====================
NOTIFY_EVERY = 30
NOTIFY_GAP = 90
_last_notify = {}


async def send_ready(bot, uid: int, name: str, items: list):
    items = sorted(items, key=lambda it: -CROP_ORDER.index(it[0]) if it[0] in CROP_ORDER else 0)
    chats = [uid] + [
        r["chat_id"]
        for r in db.execute("SELECT chat_id FROM user_chats WHERE user_id = ?", (uid,)).fetchall()
    ]
    parts = [f"{CROPS[k][1]} {CROP_NAMES[k].get(lang_of(uid), CROPS[k][0])} ×{n}" for k, n in items[:6]]
    if len(items) > 6:
        parts.append(f"…+{len(items) - 6}")
    ready_n = sum(n for _, n in items)
    b = InlineKeyboardBuilder()
    b.row(InlineKeyboardButton(
        text=f"🧺 Собрать ({ready_n})",
        callback_data=own_cb("m:harvest", uid),
    ))
    kb = b.as_markup()
    for chat_id in chats:
        group = chat_id != uid
        who = f'<a href="tg://user?id={uid}">{esc(name)}</a>, ' if group else ""
        text = tr(uid, "ready", who=who, items=" · ".join(parts), n=ready_n)
        try:
            await bot.send_message(chat_id, text, reply_markup=kb, parse_mode="HTML")
        except (TelegramForbiddenError, TelegramBadRequest):
            if group:
                db.execute("DELETE FROM user_chats WHERE user_id = ? AND chat_id = ?", (uid, chat_id))
                db.commit()
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after)
        except Exception:
            logging.exception("notify %s", chat_id)
        await asyncio.sleep(0.05)


async def notify_ready(bot):
    now = time.time()
    rows = db.execute(
        "SELECT user_id, crop_key, COUNT(*) AS n FROM plots "
        "WHERE ready_at <= ? AND notified = 0 GROUP BY user_id, crop_key",
        (now,),
    ).fetchall()
    by_user = {}
    for r in rows:
        if r["crop_key"] in CROPS:
            by_user.setdefault(r["user_id"], []).append((r["crop_key"], r["n"]))
    for uid, items in by_user.items():
        p = get_player(uid)
        if p is not None and p["notify"]:
            if now - _last_notify.get(uid, 0) < NOTIFY_GAP:
                continue
            await send_ready(bot, uid, p["name"], items)
            _last_notify[uid] = now
        db.execute(
            "UPDATE plots SET notified = 1 WHERE user_id = ? AND ready_at <= ? AND notified = 0",
            (uid, now),
        )
        db.commit()


async def notifier(bot):
    while True:
        try:
            await notify_ready(bot)
        except Exception:
            logging.exception("notifier")
        await asyncio.sleep(NOTIFY_EVERY)


async def backup_loop():
    while True:
        await asyncio.sleep(6 * 3600)
        try:
            make_backup(db)
        except Exception:
            logging.exception("backup")


@dp.error()
async def on_error(event):
    logging.exception("handler: %s", event.exception)
    cq = event.update.callback_query
    if cq:
        try:
            await cq.answer(tr(cq.from_user.id, "err"))
        except Exception:
            pass
    return True


async def set_bot_texts(bot):
    scopes = [
        BotCommandScopeDefault(),
        BotCommandScopeAllPrivateChats(),
        BotCommandScopeAllGroupChats(),
        BotCommandScopeAllChatAdministrators(),
    ]
    cmds_ru = [
        BotCommand(command="start", description="старт"),
        BotCommand(command="farm", description="ферма / статус"),
        BotCommand(command="harvest", description="сбор урожая"),
        BotCommand(command="plant", description="посадить все"),
        BotCommand(command="shop", description="магазин семян"),
        BotCommand(command="balance", description="баланс"),
        BotCommand(command="top", description="топ"),
        BotCommand(command="stats", description="статистика"),
        BotCommand(command="help", description="список всех команд"),
    ]
    if GARDEN_ON:
        cmds_ru.append(BotCommand(command="garden", description="вредители"))
    if CASINO_ON:
        cmds_ru.append(BotCommand(command="casino", description="слоты"))
    cmds_en = [
        BotCommand(command="start", description="start"),
        BotCommand(command="farm", description="farm status"),
        BotCommand(command="harvest", description="harvest"),
        BotCommand(command="plant", description="plant all"),
        BotCommand(command="shop", description="shop"),
        BotCommand(command="balance", description="balance"),
        BotCommand(command="top", description="top"),
        BotCommand(command="stats", description="stats"),
        BotCommand(command="help", description="all commands"),
    ]
    for scope in scopes:
        try:
            await bot.set_my_commands(cmds_ru, scope=scope)
            await bot.set_my_commands(cmds_en, scope=scope, language_code="en")
        except Exception:
            logging.exception("commands")
    try:
        await bot.set_my_description(tr("ru", "bot_desc"))
        await bot.set_my_short_description(tr("ru", "bot_short"))
    except Exception:
        pass




# ==================== АДМИН + РАССЫЛКА ====================
def all_chats() -> list:
    ids = {r["user_id"] for r in db.execute("SELECT user_id FROM players")}
    ids |= {r["chat_id"] for r in db.execute("SELECT DISTINCT chat_id FROM user_chats")}
    return sorted(ids)


async def send_broadcast(bot, text: str):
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
                    await bot.send_message(chat_id, text, parse_mode=None)
                sent = True
            except TelegramRetryAfter as e:
                if attempt == 1:
                    await asyncio.sleep(e.retry_after)
                    continue
            except TelegramForbiddenError:
                if chat_id < 0:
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
    import importlib.util
    import sys
    _ap = Path(__file__).resolve().parent / "admin_panel.py"
    if not _ap.exists():
        raise FileNotFoundError(f"нет файла {_ap}")
    _spec = importlib.util.spec_from_file_location("admin_panel", _ap)
    admin_panel = importlib.util.module_from_spec(_spec)
    sys.modules["admin_panel"] = admin_panel
    _spec.loader.exec_module(admin_panel)
    admin_panel.setup_admin(
        db, CROPS, CROP_ORDER, CURRENCY, CURRENCY_EMOJI, fmt_num, seed_price,
        send_broadcast, all_chats, MAX_PLOTS_LIMIT,
    )
    dp.include_router(admin_panel.router)
    ADMIN_ON = True
    logging.info("Админ-панель подключена (%s)", _ap)
except Exception as _e:
    ADMIN_ERR = f"{type(_e).__name__}: {_e}"
    logging.exception("Админ-панель не подключена")

# --- вход в админку (жёстко в main, ловит любой формат) ---
def _stm_password_from_text(text: str) -> str:
    if not text:
        return ""
    t = text.strip()
    # /stm@Bot password | /stm password | stm password
    for pref in ("/stm", "/admin", "stm", "admin"):
        low = t.lower()
        if low.startswith(pref):
            rest = t[len(pref):].strip()
            if rest.startswith("@"):
                bits = rest.split(maxsplit=1)
                rest = bits[1].strip() if len(bits) > 1 else ""
            return rest
    return ""


@dp.message(F.text.regexp(r"(?i)^(/stm|/admin|stm|admin)(@\w+)?(\s|$)"))
async def cmd_stm_main(message: Message, state: FSMContext):
    """Ловит /stm, /admin, stm, admin — в любом чате, но пускает только из ЛС."""
    text = message.text or ""
    logging.info("STM caught uid=%s chat=%s text=%r admin_on=%s",
                 message.from_user.id if message.from_user else None,
                 message.chat.type, text[:80], ADMIN_ON)

    if message.chat.type != "private":
        return await message.answer("Админка только в <b>личке</b> с ботом.\nНапиши боту в личные сообщения.", parse_mode="HTML")

    if not ADMIN_ON:
        err = esc(ADMIN_ERR)
        return await message.answer(
            "⚠️ Админка не подключена.\n<code>" + err + "</code>\n"
            "Рядом с main.py должен лежать admin_panel.py",
            parse_mode="HTML",
        )

    pwd = _stm_password_from_text(text)
    try:
        import admin_panel as _ap_mod
        await _ap_mod._do_login(message, state, pwd)
    except Exception as e:
        logging.exception("stm handler failed")
        await message.answer(
            f"Ошибка входа: <code>{type(e).__name__}: {e}</code>\n"
            f"ADMIN_ON={ADMIN_ON}",
            parse_mode="HTML",
        )


async def main():
    if not TOKEN:
        raise SystemExit("Задай BOT_TOKEN или token.txt")
    logging.basicConfig(level=logging.INFO)
    bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    global _bot_username
    me = await bot.get_me()
    _bot_username = me.username
    await set_bot_texts(bot)
    print(f"🚀 Огородник · {DB_PATH} · casino={CASINO_ON} garden={GARDEN_ON} admin={ADMIN_ON}")
    await bot.delete_webhook(drop_pending_updates=True)
    bg = [asyncio.create_task(notifier(bot)), asyncio.create_task(backup_loop())]
    try:
        await dp.start_polling(bot)
    finally:
        for t in bg:
            t.cancel()


if __name__ == "__main__":
    asyncio.run(main())
