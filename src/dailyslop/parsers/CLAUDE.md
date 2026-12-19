# Parsers and game facts

- `src/dailyslop/parsers/`: one module per game. A parser takes raw message text and returns a
  parsed score or `None` if it isn't that game. The score has `.puzzle`, `.total`, `.detail`
  (short text shown beside the total, e.g. Chainle's `71%`), `.extra` (text for a single day's
  board only: emoji, round scores, ...) and `.display()`. `Game.puzzle_label` controls how a
  puzzle id is shown (MapTap shows dates).

## Game facts
- **Krillion** (verified against real posts): `Krillion #<n> 🦐`, the total, then 7 emoji, each a
  rarity tier: ⬛ 0, 🫧 10, 🐟 30, 🦑 60, 🏮 85, 🌟 100. The points must sum to the total (max 700),
  otherwise the post is unparseable. `Krillion ∞ #n` is a different game and is ignored.
- **MapTap** (verified in heavy daily use): `www.maptap.gg <Month> <day>` / five `<score><emoji>` tokens / `Final score: N`.
  No puzzle number or year, so the puzzle id is the date's ordinal, with the year inferred from
  today's UTC date (the most recent of next/this/last year that is at most a day in the future,
  so `January 1` seen on Dec 31 UTC is tomorrow, not last January). Final score is out of
  1000. Rounds are weighted `(1, 1, 2, 3, 3)`, **inferred** from the first real samples (94 92 100
  91 90 -> 929, 100 69 88 100 93 -> 924, 100 100 85 99 31 -> 760), so the parser enforces it
  only within `TOLERANCE` (5). Heavy daily use since has produced no rejected posts. If one is
  ever rejected, fix the weights or loosen the check; don't assume the formula is right.
- **Chainle:** `Chainle #N · 2,837 🔗` / `Beat 71% of players` / a line of 5 squares (🟥🟧🟨🟩) /
  an optional link (the game's site is chainle.io, which real posts link; `chainle.org` is a
  different site, but its links are accepted too). Any
  extra line with no letters or digits is ignored; the squares may be glued to the link and the
  header may end in a decorative `🔗` (both seen in real posts). Ranked by total (max 5,000;
  chainle.io doesn't say higher is better, but points accumulate); the percentile is the
  `detail` and the squares are the `extra`. Any other text makes it unparseable. Built from four
  real posts, since chainle.io shows no share text.
- **Wordle** (verified against real wins: 4 stored scores, 3 players; a fail, hard mode and the colour-blind palette not yet seen): `Wordle 1,234 3/6`
  (optional `*` = hard mode; `X/6` = fail), then one 5-square row per guess. The grid must agree
  with the header (row count; last row green iff solved). Fewest guesses wins; a fail counts as
  7. The `extra` is greens per guess.
- **Connections** (verified against real posts): `Connections` / `Puzzle #512` / rows
  of 4 of 🟨🟩🟦🟪. A one-colour row is a solved group, a mixed row a mistake; 4 mistakes end the
  game. Score = guesses made (4 = perfect, 7 at most for a win); a fail counts as 8. Fewest
  wins. Inconsistent grids (unfinished, a colour solved twice, play after 4 mistakes) are left
  alone. The `extra` is the solve order, with ❌ for each mistake.
- **Farflung** (one real post): `Farflung #46 · 205/500 km` / five tier words joined by `·` / optional
  `farflung.game` link. Points: Farflung 100, Elusive 85, Rare 70, Uncommon 55, Common 40, Miss 0.
  The total must equal their sum (max 500). The words are shown as stand-in emoji
  (🏠 🚗 ✈️ 🚀 🛸, ⬛ for a miss; an interim measure) in `extra`; `km` is dropped.
- **Metazooa** (five real posts, one with a hint, and the share template in the site's own JS): `<emoji> Animal
  #1232 <emoji>` (random emoji each time) / `I figured it out in 6 guesses!` (`1 guess!`) or `I was
  stumped by today's game!` / one square per guess / `🔥 1 | Avg. Guesses: 6`, a line of spaces,
  `https://metazooa.com`, `#metazooa` (the trailer lines are accepted as optional, in order).
  20 guesses a day. A square is the guess's distance from the answer as a share of the maximum:
  🟥 ≥60%, 🟧 ≥40%, 🟨 ≥20%, 🟩 closer. So 🟩 means *close*, not correct: a win ends on 🟩 but
  can have 🟩 earlier, and a stumped game can contain 🟩. The site writes "N guesses" from the
  square count, so they must match. A hint shows as 3 squares and counts as 3 guesses (real post:
  3 guesses + hint + answer = 7), and can't be bought with 3 or fewer left, so stumped is always
  exactly 20 squares. Fewest wins; stumped counts as 21 (`detail` "stumped"); the squares are
  the `extra`. Practice games (`Practice` instead of `Animal #N`) and Metaflora (`Plant #N`, 🟫
  for far) are not matched.
