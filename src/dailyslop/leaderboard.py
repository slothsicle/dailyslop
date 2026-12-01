"""Leaderboard text rendering and paging. No Discord code here."""

from __future__ import annotations

from dataclasses import dataclass

PAGE_SIZE = 5  # daily boards: each player may take two lines (name + extra)
AVERAGE_PAGE_SIZE = 10  # weekly/monthly/all-time: one line per player
EXTRA_INDENT = "\u2003\u2003"  # two em spaces: lines the extra up under the name
MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}


@dataclass(frozen=True)
class Entry:
    """One leaderboard line."""

    name: str
    value: str  # already formatted for display, e.g. "365" or "412.5 avg · 8 plays"
    extra: str = ""  # shown last, only on single-day boards (Krillion's emoji row)


def page_size_for(scope: str) -> int:
    """Rows per page for a board period."""
    return PAGE_SIZE if scope == "daily" else AVERAGE_PAGE_SIZE


def page_count(entries: list[Entry], page_size: int = PAGE_SIZE) -> int:
    return max(1, -(-len(entries) // page_size))


def render_page(entries: list[Entry], page: int, page_size: int = PAGE_SIZE) -> str:
    """Render one page (0-indexed; out-of-range pages are clamped).

    Each player is one line (rank, name, value); if they have an extra (emoji, round scores)
    it goes on a second line underneath so it can't wrap awkwardly on a narrow screen.
    """
    if not entries:
        return "_No scores yet._"
    page = min(max(page, 0), page_count(entries, page_size) - 1)
    start = page * page_size
    lines = []
    for rank, entry in enumerate(entries[start : start + page_size], start=start + 1):
        marker = MEDALS.get(rank, f"`{rank}.`")
        lines.append(f"{marker} **{entry.name}** · {entry.value}")
        if entry.extra:
            lines.append(EXTRA_INDENT + entry.extra)
    return "\n".join(lines)


def quote_annotation(text: str, limit: int = 400) -> str:
    """Format a person's comment as a Discord quote, shortened if it's long."""
    text = text.strip()
    if not text:
        return ""
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return "\n".join(f"> {line}" for line in text.splitlines())


MAX_NAMES = 3  # more tied players than this are summed up as "and N others"


def join_names(names: list[str]) -> str:
    """'A', 'A and B', 'A, B and C', 'A, B and 2 others'."""
    if len(names) > MAX_NAMES:
        names = [*names[: MAX_NAMES - 1], f"{len(names) - MAX_NAMES + 1} others"]
    if len(names) < 2:
        return "".join(names)
    return f"{', '.join(names[:-1])} and {names[-1]}"


def perfect_standing(count: int, rival_count: int, rival_names: list[str]) -> str:
    """Where a player's perfect-game count puts them on the server."""
    if count > rival_count:
        return "That's the most on the server."
    names = [f"**{n}**" for n in rival_names]
    if count == rival_count:
        return f"They're tied with {join_names(names)} for the most on the server."
    verb = "leads" if len(names) == 1 else "lead"
    return f"{join_names(names)} {verb} with {rival_count}."
