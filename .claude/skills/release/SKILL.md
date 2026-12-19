---
name: release
description: Version, tag, publish and deploy dailyslop. Use whenever work is merged into main and pushed, or when asked to release or deploy the bot.
---

# Releases and deploying
Whenever work is merged into `main` and pushed, version it in the same step (don't wait to be
asked), as the earlier releases were cut:
1. Pick the bump: **minor** (0.3.0 -> 0.4.0) for a new game, command or user-visible feature;
   **patch** (0.3.0 -> 0.3.1) for fixes, parser corrections, docs or cleanups. A schema migration
   alone is not a reason for a minor bump. If unsure, pick patch and say so.
2. Edit `version` in `pyproject.toml` and add a line for it to the "Done" list in `ROADMAP.md`.
3. Run `pytest` and `ruff check .`. Commit as `Release vX.Y.Z`, then `git tag vX.Y.Z` and
   `git push origin main vX.Y.Z`. Only tag `main`.
   For **minor** bumps only, also publish a GitHub release (tags alone don't show as Releases):
   `gh release create vX.Y.Z --verify-tag --title vX.Y.Z --notes-file <file>`, with notes laid out
   as in the existing releases: a one-line summary, **Features**, **Upgrading** (migrations,
   deploy steps) and **Known limitations**. Patches get a tag but no GitHub release.
4. If the release adds a migration, say so in the deploy instructions and have the user take a
   backup first (`sudo systemctl start dailyslop-backup`). Pushing is the user's call: ask first
   unless they already said to push.
5. Deploying: `ssh slothbots` works non-interactively from this machine (user `admin`), but only
   while the user's ssh-agent holds the unlocked key (`ssh-add -t 8h ~/.ssh/id_ed25519`); on
   `Permission denied (publickey)`, ask them to run that. After the push, ask before deploying
   unless the user already said to. Then run the "Updating the bot" steps from `docs/deploy.md`
   (`git pull`, `pip install -r requirements.txt -e .`, copy the unit files if they changed,
   restart, with the backup first if there is a migration) and confirm with
   `systemctl is-active dailyslop` plus a `Logged in as` line in the journal (it takes ~8s).
