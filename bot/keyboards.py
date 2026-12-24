import random

from bot.models import (
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)
from bot.storage import CurriculumStore


class KeyboardBuilder:
    def __init__(
        self,
        curriculum: CurriculumStore,
        nav_buttons: tuple[str, ...],
        emojis: tuple[str, ...] = (),
    ) -> None:
        self._curriculum = curriculum
        self._nav_buttons = nav_buttons
        self._emojis = emojis

    def _decorate(self, label: str) -> str:
        if not self._emojis:
            return label
        left, right = random.choices(self._emojis, k=2)
        return f"{left} {label} {right}"

    def get_menu_options(self, path: tuple[str, ...]) -> tuple[str, ...]:
        """Return valid child button labels for a menu path, or empty tuple if not a menu."""
        node = self._curriculum.get_node(path)
        if isinstance(node, dict):
            return tuple(node.keys())
        return ()

    def build_menu(self, path: tuple[str, ...]) -> ReplyKeyboardMarkup:
        rows: list[list[KeyboardButton]] = [
            [{"text": self._decorate(label)}] for label in self.get_menu_options(path)
        ]

        if path and self._nav_buttons:
            rows.append(
                [{"text": self._decorate(label)} for label in self._nav_buttons]
            )

        return {
            "keyboard": rows,
            "resize_keyboard": True,
            "is_persistent": True,
        }

    def build_confirm_inline(
        self,
        label: str,
        callback_data: str,
    ) -> InlineKeyboardMarkup:
        return {"inline_keyboard": [[{"text": label, "callback_data": callback_data}]]}
