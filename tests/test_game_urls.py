from dailyslop.games import GAMES


def test_every_game_links_to_its_website():
    for game in GAMES.values():
        assert game.url.startswith("https://"), game.key
