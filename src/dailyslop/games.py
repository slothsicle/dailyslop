"""Registry of supported games. Adding a game = add its parser module and one entry here."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from dailyslop.parsers import chainle, connections, farflung, krillion, maptap, metazooa, wordle


def default_label(puzzle: int) -> str:
    return f"#{puzzle}"


@dataclass(frozen=True)
class Game:
    key: str  # stable id stored in the database
    title: str
    # parse(text) -> object with .puzzle, .total, .detail and .display(), or None
    parse: Callable[[str], Any | None]
    higher_is_better: bool
    # How a puzzle id is shown to people (e.g. "#125", or "Nov 17" for date-based games).
    puzzle_label: Callable[[int], str] = default_label
    # If set, a score of exactly this is a "perfect game": it is congratulated and counted
    # instead of being announced as a record.
    perfect_total: int | None = None
    # The game's website; the board title links to it. Empty = no link.
    url: str = ""


GAMES: dict[str, Game] = {
    "krillion": Game(
        "krillion", "Krillion", krillion.parse, higher_is_better=True, url="https://krillion.io"
    ),
    "maptap": Game(
        "maptap",
        "MapTap",
        maptap.parse,
        higher_is_better=True,
        puzzle_label=maptap.puzzle_label,
        perfect_total=maptap.MAX_SCORE,
        url="https://www.maptap.gg",
    ),
    "chainle": Game("chainle", "Chainle", chainle.parse, higher_is_better=True, url="https://chainle.io"),
    "farflung": Game("farflung", "Farflung", farflung.parse, higher_is_better=True, url="https://farflung.game"),
    # Fewest guesses wins for these three.
    "wordle": Game(
        "wordle", "Wordle",
        wordle.parse,
        higher_is_better=False,
        url="https://www.nytimes.com/games/wordle/index.html",
    ),
    "connections": Game(
        "connections",
        "Connections",
        connections.parse,
        higher_is_better=False,
        url="https://www.nytimes.com/games/connections",
    ),
    "metazooa": Game("metazooa", "Metazooa", metazooa.parse, higher_is_better=False, url="https://metazooa.com"),
}
