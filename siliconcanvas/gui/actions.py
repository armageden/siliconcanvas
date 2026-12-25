"""Stable action registry shared by menus, shortcut help, and future palettes."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QObject
from PySide6.QtGui import QAction, QIcon, QKeySequence

_CATEGORY_PREFIXES: dict[str, str] = {
    "file": "File",
    "edit": "Edit",
    "view": "View",
    "tools": "Tools",
    "help": "Help",
}


def category_for(action_id: str) -> str:
    prefix = action_id.split(".", 1)[0]
    return _CATEGORY_PREFIXES.get(prefix, "General")


@dataclass(frozen=True)
class ActionSpec:
    """Stable metadata for one window action."""

    id: str
    label: str
    category: str
    shortcut: str | None = None
    icon: str | None = None
    checkable: bool = False
    tooltip: str = ""

    @property
    def plain_label(self) -> str:
        return self.label.replace("&", "").strip()


@dataclass
class RegisteredAction:
    spec: ActionSpec
    action: QAction
    handler: Callable | None = None


class ActionRegistry:
    """Creates and tracks QActions with stable IDs and default metadata."""

    def __init__(self, parent: QObject, icon_lookup: Callable[[str], QIcon] | None = None) -> None:
        self._parent = parent
        self._icon_lookup = icon_lookup
        self._entries: dict[str, RegisteredAction] = {}

    def register(
        self,
        action_id: str,
        text: str,
        slot: Callable,
        *,
        shortcut: str | None = None,
        checkable: bool = False,
        icon: str | None = None,
        tooltip: str | None = None,
    ) -> QAction:
        if action_id in self._entries:
            raise ValueError(f"duplicate action id: {action_id}")
        action = QAction(text, self._parent)
        action.setObjectName(action_id)
        action.setData(action_id)
        action.setCheckable(checkable)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        if icon and self._icon_lookup is not None:
            action.setIcon(self._icon_lookup(icon))
        action.setToolTip(tooltip if tooltip is not None else text.replace("&", ""))
        action.triggered.connect(slot)
        spec = ActionSpec(
            id=action_id,
            label=text,
            category=category_for(action_id),
            shortcut=shortcut,
            icon=icon,
            checkable=checkable,
            tooltip=action.toolTip(),
        )
        self._entries[action_id] = RegisteredAction(spec=spec, action=action, handler=slot)
        return action

    def get(self, action_id: str) -> QAction:
        return self._entries[action_id].action

    def entry(self, action_id: str) -> RegisteredAction:
        return self._entries[action_id]

    def entries(self) -> list[RegisteredAction]:
        return list(self._entries.values())

    def specs(self) -> list[ActionSpec]:
        return [entry.spec for entry in self._entries.values()]

    def shortcuts(self) -> list[tuple[str, str]]:
        """Return unique command label and shortcut pairs using static labels."""
        rows: list[tuple[str, str]] = []
        seen: set[str] = set()
        ordered = sorted(self._entries.values(), key=lambda entry: entry.spec.plain_label.casefold())
        for entry in ordered:
            shortcut = entry.action.shortcut().toString()
            if not shortcut or shortcut in seen:
                continue
            seen.add(shortcut)
            rows.append((entry.spec.plain_label, shortcut))
        return rows
