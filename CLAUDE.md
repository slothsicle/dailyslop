# dailyslop

Discord bot that keeps #general clean of daily-game score spam. When someone pastes a
score, the bot deletes it, posts a compact reformatted version, and shows a per-game
leaderboard. User-facing docs are in `README.md` and `docs/`; this file is for working on the code.

## Status
Seven games are supported (Krillion, Chainle, MapTap, Farflung, Wordle, Connections, Metazooa) and the bot runs on a
real server (two Discord servers so far). `bot.py` has no unit tests (the tests cover the pure
modules), so changes to it are only proven by running the bot; what is still unverified against
real posts or a live server is listed in `ROADMAP.md`.

## Commands
- Setup: `python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt -e '.[dev]'`
  (`requirements.txt` pins the runtime dependencies to what production runs; bump it deliberately,
  Dependabot opens PRs for it)
- Config: copy `.env.example` to `.env` and set `DISCORD_TOKEN` (never commit `.env`).

## Layout
- `bot.py`: Discord glue only; keep logic out of it.
- The bot needs the Message Content *and* Server Members privileged intents.

## Behaviour to preserve
- **Visibility:** a score shows on server G's board if it was pasted in G, or if its author opted
  in to sharing AND is currently a member of G. Decided at read time, so changing a preference
  needs no migration. Sharing users get one score per puzzle globally (if copies from several
  servers exist, e.g. pasted while private, the latest paste wins); everyone else one per puzzle
  per server. Default is private.
- **Boards** (`boards.SCOPES`): `daily` = the latest puzzle anyone has a score for (raw totals,
  `extra` on a second line under each player, normal text, not monospace); `weekly` = the last 7
  *puzzle days* up to that puzzle; `monthly` = the UTC calendar month by when the score was
  posted; `all-time`. The last three are per-player **averages** and never show `extra`.
- **`/leaderboard game`** takes only the game; the period is a row of buttons. The reply deletes
  itself after 5 minutes (`LEADERBOARD_TTL`). The bot's auto-posts are always the daily board and
  have no period buttons. An auto-post shows the board for the puzzle that was just pasted
  (`build_board(..., puzzle=...)`), not the latest one, so someone in a timezone ahead (already on
  the next date) doesn't hide the day everyone else is still playing. `/leaderboard` opens on the latest
  puzzle; its Daily board has Earlier day / Later day buttons (`boards.daily_puzzles`) to step
  through the puzzles that have scores.
- **Board title link:** `Game.url` is the game's website; `bot.board_embed` sets it as the embed
  `url`, so the whole title is the link (Discord embed titles can't link a single word). Adding a
  game needs a url too.
- **Grid games:** Wordle and Connections scores expose `.grid` (the pasted rows). `bot.post_share`
  puts it between the header line and the comment, above the board embed. Not stored in the DB.
- **Records** (`boards.find_records`): after a score is stored, `post_share` checks whether it
  strictly beats (ties don't count) every other *single-day* score in the weekly / monthly /
  all-time window on this server (same windows as the boards), and the player's own scores in
  that window. Only the biggest window is reported for each, and a personal best is dropped when
  a server record of the same or a bigger window covers it. A window needs `MIN_RECORD_PUZZLES`
  (3) earlier puzzle days. A personal best is a 🎉 line on the post, with no ping. A server
  record is its own 🏆 message, so it survives post replacement (`/purge` treats it like any
  other bot message), and pings only the previous holders who are still members
  (`AllowedMentions` limited to them; never everyone or roles). Nothing is stored, so replacing a
  record-setting score announces it again.
- **Perfect games** (`Game.perfect_total`, MapTap only: 1,000): such a score gets its own 💯
  message with the player's count of perfect games among this server's visible scores
  (`Records.perfect_count`) and the server standing against other current members (`rivals`;
  `leaderboard.perfect_standing`), instead of any server record or personal best. Separate from
  the score post, so post replacement leaves it. Pings only `Records.dethroned`: leaders the
  player was level with and has now passed (never on a tie; `AllowedMentions` limited to them).
  No minimum history, nothing stored, so replacing a perfect score announces and pings again. Windows containing a 1,000 can't be beaten (ties don't count).
- **`/checkperms`** (anyone, ephemeral): `bot.permission_report` computes the bot's permissions in
  the invoking channel (`channel.permissions_for(me)` vs `me.guild_permissions`) and
  `permcheck` turns them into findings: a gap server-wide means the role, a gap only here means a
  channel/category override. Also flags a timed-out bot, an invisible channel (the command
  still works there) and an incomplete member cache. Needs View Channel, Send Messages (Send
  Messages in Threads in a thread), Embed Links, Read Message History, Manage Messages.
- **Replacing posts:** posting a score deletes the bot's previous post for the same
  channel + game + puzzle (never another game or day, never anyone else's messages). A new post
  carries only its own author's comment, so a replaced post's comment is lost; that is
  accepted. A per-channel lock stops two quick pastes deleting each other's posts.
- **`/purge [limit] [all]`** (anyone can run it): deletes the bot's own messages among the last
  `limit` (default 200, max 1000), except each game's newest-puzzle post (`db.latest_post_ids`);
  `all:true` deletes those too. Only ever the bot's messages, and scores are never touched.
- **Repeat pastes:** same puzzle already stored with a different total or `extra` -> a public
  prompt (not ephemeral: Discord only allows that for interactions) with buttons only the poster
  can press. Replace swaps the stored score (for sharing users, in every server) and the post;
  Keep old, or 60s of silence, deletes the prompt and the paste. An identical repeat just gets a
  short notice.
- The bot posts the compact message *before* deleting the original, so a failed post never loses
  a score.

## Conventions
- Adding a game = one parser module plus its tests, one entry in `games.py`.
- Parsers are pure functions with no Discord or database code.
- **If no complete, valid score is found in a message, the bot must leave it alone.** Never
  delete a message we couldn't confidently parse. Parsers stay strict about their own format;
  `handler.find_shares` locates share blocks inside longer messages (comment above or below,
  several scores at once) and the leftover text is reposted as a quote with the first new
  score. Messages with >500 chars of other text or >30 lines are left alone.
- **Escape:** a `\` at the start of the message, or of any line of it, makes the bot ignore the
  whole message. Some parsers search for their header rather than anchor to it, so this is checked
  on leftover lines too.
- Never print or log the Discord token.
- Runtime dependencies are pinned in `requirements.txt` (what production runs); bump them
  deliberately. On the server the data directory and backups are `700`/`600` (`UMask=0077`).
- **Puzzle numbers are sanity-checked** (`handler.puzzle_is_plausible`): a score whose puzzle is
  more than ~2 days ahead of what the newest stored puzzle plus elapsed time allows is treated as
  forged: the whole message is left alone and nothing is stored. The first score for a game is
  always accepted.
- **Keep the docs current.** When behaviour changes, update `README.md` (user-facing),
  this file, `ROADMAP.md`, `src/dailyslop/parsers/CLAUDE.md` (share formats, scoring) and
  `.claude/skills/release/SKILL.md` (release steps).
- If a real post is rejected, fix the parser rather than assuming the post is wrong.
- Read `src/dailyslop/parsers/CLAUDE.md` before changing a game's parser, scoring or parser tests.

## Delegation
Opus runs the main session; Sonnet subagents (`.claude/agents/`) take work that doesn't need it, to
save tokens. This is the user's standing request to use them, so don't ask first.
- **`implementer`**: changes whose design is settled and that take more than a few edits (a parser
  from known sample posts, tests, mechanical refactors, docs updates).
- **`researcher`**: reading a lot to get a short answer (logs, git history, discord.py's source).
- For the built-in `Explore` and `general-purpose` agents, pass `model: "sonnet"`.
- **Keep in the main session:** design decisions, working out an unclear bug, ambiguous share
  formats, migrations, anything touching visibility or message deletion, reviewing diffs,
  talking to the user, and all commits, pushes, releases and deploys.
- **Don't delegate small jobs.** A subagent starts cold and reloads this file, so a few edits or
  reading a couple of files is cheaper done directly. Use one agent at a time unless the pieces
  are independent and touch different files.
- **Brief it fully:** it sees none of the conversation. Give the goal and why, the decisions
  already made, the relevant files, sample posts verbatim, and what done looks like.
- Read the resulting diff before committing; don't redo the work. For corrections, continue the
  same agent with `SendMessage` rather than starting a new one. If it fails twice, take over.

## Releases
Whenever work is merged into `main` and pushed, version it in the same step (don't wait to be
asked): follow the `release` skill (`.claude/skills/release/SKILL.md`), which also covers deploying.
- Only tag `main`.
- Pushing is the user's call: ask first unless they already said to push. After the push, ask
  before deploying unless the user already said to.
- If a release adds a migration, take a backup before deploying
  (`sudo systemctl start dailyslop-backup`).
