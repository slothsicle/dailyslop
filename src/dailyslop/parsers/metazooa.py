"""Parser for Metazooa share text (metazooa.com: guess the day's mystery animal).

Format (from real posts, and matching the share template in the site's own code):
    🐜 Animal #1232 🦥                    <- the emoji on either side vary from post to post
    I figured it out in 6 guesses!       <- or "I was stumped by today's game!"
    🟧🟨🟨🟨🟨🟩                        <- one square per guess, coloured by distance
    🔥 1 | Avg. Guesses: 6               <- the player's streak and average (optional)
    https://metazooa.com                 <- optional
    #metazooa                            <- optional

There are 20 guesses a day. Each square is that guess's distance from the answer on the tree
of life, as a share of the maximum: 🟥 at least 60%, 🟧 at least 40%, 🟨 at least 20%, 🟩 closer
than that. So 🟩 means close, not correct: a win ends on 🟩 (distance zero), but a near miss
can be 🟩 too, and so can squares in a stumped game. The site writes "N guesses" from the
number of squares, so they must agree. A hint costs three guesses and shows as three squares
(a real post: 3 guesses, a hint, then the answer = 🟧🟧🟧🟨🟨🟨🟩, "7 guesses"), so hints are in
the score, and since a hint can't be bought with 3 or fewer guesses left, a stumped game always
has exactly 20 squares. Fewer guesses is better; a stumped game counts as 21.
Practice games say `Practice` instead of `Animal #N` and are not matched, and neither is
Metaflora (`Plant #N`, with 🟫 for far guesses), a different game.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MAX_GUESSES = 20
FAIL_TOTAL = MAX_GUESSES + 1
SQUARES = set("🟥🟧🟨🟩")
SOLVED = "🟩"  # the colour of the winning guess (but also of any very close one)

# Decorations around the header are emoji: anything but letters, digits and spaces.
_HEADER = re.compile(r"^[^\w\s]*\s*Animal\s+#(\d{1,3}(?:,?\d{3})*)\s*[^\w\s]*$")
_WON = re.compile(r"^I figured it out in (\d+) guess(?:es)?!$")
_STUMPED = re.compile(r"^I was stumped by today's game!$")
_STREAK = re.compile(r"^🔥\s*\d+\s*\|\s*Avg\. Guesses:\s*\d+(?:\.\d+)?$")
_LINK = re.compile(r"^(?:https?://)?(?:www\.)?metazooa\.com/?$", re.IGNORECASE)
_TAG = re.compile(r"^#metazooa$", re.IGNORECASE)


@dataclass(frozen=True)
class MetazooaScore:
    puzzle: int
    total: int  # guesses, or 21 if stumped
    solved: bool
    squares: str  # one square per guess

    @property
    def detail(self) -> str:
        return "" if self.solved else "stumped"

    @property
    def extra(self) -> str:
        return self.squares  # shown on that day's board, not on aggregated ones

    def display(self) -> str:
        shown = f"{self.total}" if self.solved else "X"
        return f"Metazooa #{self.puzzle:,} · {shown}/{MAX_GUESSES} · {self.squares}"


def _squares(line: str) -> str | None:
    chars = [ch for ch in line if not ch.isspace() and ch != "️"]
    if not chars or any(ch not in SQUARES for ch in chars):
        return None
    return "".join(chars)


def parse(text: str) -> MetazooaScore | None:
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    if not 3 <= len(lines) <= 6:
        return None
    header = _HEADER.match(lines[0])
    if not header:
        return None
    won = _WON.match(lines[1])
    if not won and not _STUMPED.match(lines[1]):
        return None
    squares = _squares(lines[2])
    if squares is None:
        return None

    # Whatever follows must be the trailer, in order, each part optional.
    rest = lines[3:]
    for pattern in (_STREAK, _LINK, _TAG):
        if rest and pattern.match(rest[0]):
            rest = rest[1:]
    if rest:
        return None

    if won and (int(won.group(1)) != len(squares) or squares[-1] != SOLVED):
        return None
    if not won and len(squares) != MAX_GUESSES:
        return None

    return MetazooaScore(
        puzzle=int(header.group(1).replace(",", "")),
        total=int(won.group(1)) if won else FAIL_TOTAL,
        solved=bool(won),
        squares=squares,
    )
