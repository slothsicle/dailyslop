"""Metazooa. The four samples are real posts, pasted as-is (including the line of spaces); they
match the share template in metazooa.com's own code."""

from dailyslop.games import GAMES
from dailyslop.handler import find_shares
from dailyslop.parsers import metazooa
from dailyslop.parsers.metazooa import FAIL_TOTAL, parse

STUMPED = """🐜 Animal #1232 🦥
I was stumped by today's game!
🟥🟥🟥🟥🟥🟥🟥🟥🟥🟥🟥🟥🟥🟥🟧🟧🟧🟨🟨🟨
🔥 0 | Avg. Guesses: 0

https://metazooa.com
#metazooa"""

SIX = """🫎 Animal #1232 🐆
I figured it out in 6 guesses!
🟧🟨🟨🟨🟨🟩
🔥 1 | Avg. Guesses: 6

https://metazooa.com
#metazooa"""

SIX_B = """🐍 Animal #1232 🦓
I figured it out in 6 guesses!
🟨🟨🟨🟨🟨🟩
🔥 1 | Avg. Guesses: 6

https://metazooa.com
#metazooa"""

NINE = """🦜 Animal #1232 🐍
I figured it out in 9 guesses!
🟨🟨🟨🟨🟧🟨🟨🟨🟩
🔥 1 | Avg. Guesses: 9

https://metazooa.com
#metazooa"""

HINT = """🐕 Animal #1232 🐦‍⬛
I figured it out in 7 guesses!
🟧🟧🟧🟨🟨🟨🟩
🔥 1 | Avg. Guesses: 7
    
https://metazooa.com
#metazooa"""  # 3 guesses, a hint (the three 🟨), then the answer


def test_real_wins():
    for text, guesses in ((SIX, 6), (SIX_B, 6), (NINE, 9), (HINT, 7)):
        s = parse(text)
        assert (s.puzzle, s.total, s.solved, s.detail) == (1232, guesses, True, "")
    s = parse(SIX)
    assert s.extra == "🟧🟨🟨🟨🟨🟩"
    assert s.display() == "Metazooa #1,232 · 6/20 · 🟧🟨🟨🟨🟨🟩"


def test_real_stumped_counts_as_21():
    s = parse(STUMPED)
    assert (s.puzzle, s.total, s.solved, s.detail) == (1232, FAIL_TOTAL, False, "stumped")
    assert FAIL_TOTAL == 21
    assert s.display().startswith("Metazooa #1,232 · X/20 · 🟥")


def test_trailer_is_optional():
    assert parse(SIX.split("\n🔥")[0]).total == 6
    assert parse(SIX.replace("#metazooa", "")).total == 6
    assert parse(SIX.replace("https://metazooa.com", "")).total == 6


def test_one_guess_and_decimal_average():
    one = "🦉 Animal #1300 🦉\nI figured it out in 1 guess!\n🟩\n🔥 12 | Avg. Guesses: 7.4"
    s = parse(one)
    assert (s.puzzle, s.total) == (1300, 1)


def test_grid_must_agree_with_the_sentence():
    assert parse(SIX.replace("🟧🟨🟨🟨🟨🟩", "🟧🟨🟨🟨🟩")) is None  # 5 squares for 6 guesses
    assert parse(SIX.replace("🟧🟨🟨🟨🟨🟩", "🟧🟨🟨🟨🟨🟨")) is None  # a win must end on 🟩
    assert parse(STUMPED.replace("🟥🟥🟥", "🟥🟥🟥🟥", 1)) is None  # 21 squares
    assert parse(STUMPED.replace("🟥🟥🟥", "🟥🟥", 1)) is None  # 19 squares
    assert parse(SIX.replace("🟧", "⬛")) is None  # not a Metazooa square
    assert parse(SIX.replace("🟧", "🟫")) is None  # Metaflora's far colour


def test_green_only_means_close():
    # A near miss is 🟩 too, so 🟩 can appear before the winning guess and in a stumped game.
    near = SIX.replace("🟧🟨🟨🟨🟨🟩", "🟧🟨🟨🟩🟨🟩")
    assert parse(near).total == 6
    assert parse(STUMPED.replace("🟨🟨🟨\n", "🟨🟩🟩\n")).total == FAIL_TOTAL


def test_hints_count_as_three_guesses_so_stumped_is_always_20():
    assert parse(HINT).total == 7  # the hint's three squares are in the count
    assert parse(STUMPED.replace("🟥🟥🟥", "", 1)) is None  # 17 squares can't be stumped


def test_practice_games_are_ignored():
    assert parse(SIX.replace("Animal #1232", "Practice")) is None


def test_other_text_is_left_alone():
    assert parse(SIX.replace("#metazooa", "#metazooa\nlol")) is None
    assert parse(SIX.replace("https://metazooa.com", "https://example.com")) is None
    assert parse(SIX.replace("Animal", "Plant")) is None  # Metaflora
    assert parse(SIX.replace("🫎 Animal", "Today's Animal")) is None


def test_found_inside_a_message_with_a_comment():
    found, leftover = find_shares("so close today\n" + NINE)
    assert [g.key for g, _ in found] == ["metazooa"]
    assert leftover == "so close today"


def test_registered_and_lower_is_better():
    game = GAMES["metazooa"]
    assert game.parse is metazooa.parse and not game.higher_is_better
