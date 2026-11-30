"""Мини-игры бота: pests.py — «Вредители на грядке», casino.py — казино «Слоты».
Подключение — в main.py (garden_game.setup и garden_game.setup_casino)."""
from .pests import setup

try:                       # казино — отдельный файл: если его нет, остальное всё равно работает
    from .casino import setup as setup_casino
except Exception:          # pragma: no cover
    setup_casino = None

__all__ = ["setup", "setup_casino"]
