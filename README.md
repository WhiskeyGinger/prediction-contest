# Prediction Contest

Weekly NFL Pick'em in Discord. Each week the bot posts polls for the closest-spread games (closing at kickoff),
scores them from ESPN's final results, and posts the week winner and season leaderboard. Just for fun, no money.

Runs every 15 minutes on GitHub Actions; no always-on hosting. Needs the `DISCORD_BOT_TOKEN` secret and a
`#prediction-contest` channel the bot can see, post in and read history in.

- **Times** are shown in Central time with daylight saving (CDT in fall, CST in winter), so a 7:20 PM game reads 7:20 PM.
- **Seasons:** points are kept per NFL season (September to February counts as the season it started in), and the
  leaderboard shows the current season only. Points from before this change count toward 2026.
- **Postponed games:** a game still not final 2 days after its scheduled kickoff counts as "no contest" (no points for
  anyone), so the week's results still post.
- **Standings backup:** after each run that changed something, the standings are also saved to the `contest-data`
  branch (data only, never merge it), **encrypted** with the `CONTEST_BACKUP_KEY` secret because this repo is public:
  players' Discord names and points can't be read by anyone outside the bot. Only the latest backup is kept. Without
  the secret, no backup is made (the run logs a warning). If GitHub's cache ever loses them, the next run restores them
  from there (it stops instead of posting if the key is missing or wrong). If
  both are empty, the bot posts no new week (so nothing is posted twice) and logs a warning; for a truly brand-new
  contest, run "Prediction contest" once with mode `fresh`.

## Picture cards
Crunch-time alerts (crunch time, overtime, upset watch, final) carry an Odds & Ends scoreboard picture: both teams'
colors (from ESPN's data), abbreviations and scores, the period and clock, and where it's on TV. The weekly Pick'em
results also get a leaderboard picture with the top 5. Polls stay native Discord polls.
- `cards.py` builds the cards on `cardkit.py`, which is shared with the other Odds & Ends scanners (keep it identical).
  Headless Chrome, preinstalled on GitHub's runners, renders them.
- If rendering or the upload fails, the message goes out exactly as before. No team or league logos are used.
- Repo variable `DISCORD_PICK_IMAGES=off` turns the pictures off.


## 📺 Live scoreboard
One message in its own channel, edited in place about once a minute by the crunch-time watcher while games are on. It
shows live games (latest and closest first, 🔥 for close late games), what's up next in the next 12 hours (Central time),
and today's finals. It covers NFL, top-25 college football and NBA (`CRUNCH_LEAGUES`), with scores from ESPN's free
public scoreboard. It never pings anyone.
- It is an Odds & Ends picture (team-color tiles: live, up next, final; CLOSE tag on tight late games), redrawn on each
  update; the text lists are the fallback. Link buttons open ESPN's live scoreboards for instant scores between updates
  (a real "refresh now" button would need an always-on bot).
- Setup: create a #live-scores channel, add a webhook, and save it as the repo secret `SCOREBOARD_WEBHOOK_URL`. With no
  secret, there is no board.
- To post or refresh it right away, run "Crunch time" with mode `board`, then pin the message. If it is deleted, the next update posts a new one.

## ⏱️ Odds & Ends starter (one cron job for every scanner)
GitHub drops many scheduled runs, but runs started through the API always start. `starter.yml` is called by **one**
cron-job.org job at :07, :22, :37 and :52 every hour (America/Chicago) and starts whichever scanners are due then
(`starter.JOBS`): crunch time, meme radar, Pick'em polls, insider buys, congress trades, the Kalshi pre-game check and 🗿 cult coins (9:52 AM, backup 11:52 AM).
The scanners keep their own GitHub schedules as backups. Crunch time is not started again while a watcher is already
running or waiting, so no extra runs pile up and get cancelled.
- Needs the repo secret `STARTER_TOKEN`: a fine-grained GitHub token with **Actions: Read and write** on
  prediction-contest, meme-radar, insider-buys, congress-trades and Kalshi-Formula-6.
- Run "Odds & Ends starter" with mode `check` to confirm the token reaches every scanner (starts nothing).

## 🩺 Health check (System status board)
`health.yml` / `health.py`, started every hour by the starter (:22 slot). Everything posts to a private #system-status
channel: one 🩺 board edited in place, one ⚠️ alert per new problem (pings you) and one ✅ when it's fixed, plus a
☀️ morning briefing at 8 AM Central.
- **Scanners:** missed, failed, stuck or queued runs, watchers that stopped, and Discord delivery errors in the newest
  finished run's log (a green run that posted nothing).
  The meme-radar side scanners (🧠 Smart money, 🕵️ Rug intel, 🔭 Mitch's trench test, 🗿 Cult coins) are checked too
  (from 2026-12-06), but only on this private board: `PRIVATE_CHECKS` keeps them off the members' 📊 Live dashboard.
- **🔁 Auto-restart:** a scanner that missed its run or failed is started again, once per problem (not stuck runs).
  Variable `STATUS_AUTO_RESTART=off` turns this off.
- **🏆 Boards:** the Kalshi 🏆 practice leaderboard, every practice scoreboard, the 📊 track record, the 🐋 whale board
  and the 🏈 pick sheet must actually update each main scan (read from the scan log); a board that errors, goes
  missing or hasn't updated in 7.5 h turns red.
- **System:** starter-token expiry (warns 14 days ahead), GitHub minutes used on the private Kalshi repo (warns at 75%
  or when on pace to pass the limit; variable `STATUS_MINUTES_LIMIT`, default 2000), Odds API credits (from the Kalshi
  scan log), data freshness (Kalshi research data, Meme radar scoreboard), 15 outside services (including Polymarket for the Kalshi 🧠 sharp bettors test, Jupiter for the meme 🤖 bot
  dry run, and the /rugcheck Cloudflare worker) plus GitHub's and
  Discord's status pages (a service counts as down after two failed checks), and the Discord bot's permissions and
  channels.
- **☀️ Briefing:** problems and restarts in the last 24 h, Kalshi live and practice results (which versions are ready
  for review), Meme radar results, credits/minutes/token, and open PRs waiting for you.
- Secrets: `STARTER_TOKEN`, `STATUS_WEBHOOK_URL`, `DISCORD_BOT_TOKEN`. For Kalshi results and freshness the token also
  needs **Contents: Read** and **Pull requests: Read** on Kalshi-Formula-6. Optional variable `STATUS_PING_USER_ID`.
- If the board's "Checked" time is more than 2 hours old, the checker itself (or the starter) stopped.

## 📊 Live dashboard
`dashboard.py`, run right after the hourly health check. The bot keeps five boards up to date in the public
📊┃dashboard channel, editing the same messages every hour: 🩺 status (public wording), 📈 Kalshi picks (record
and win % since Dec 2 by pick type, latest picks), 🐋 biggest Kalshi buys right now, 💼 insider and Congress track records vs the S&P 500,
🐸 Meme radar paper results (current version; its alerts stay in the private channel). Practice tests stay private. Update `LIVE` when a Kalshi pick type is paused or turned back on;
`RECORD_SINCE` sets where the board's record starts.

## 🗂️ Server layout (one-time)
`layout.yml` / `layout.py`, run by hand: mode `plan` prints the changes, `apply` makes them (bot needs Manage Channels).
Emoji-prefixed names (`📈┃kalshi-picks`), divider sections (START HERE, KALSHI, SMART MONEY, SPORTS, FREEBIES,
COMMUNITY, plus 🐸 CRYPTO with 🎓┃graduates and 🕵️┃rug-wallets, and private 🏠 PERSONAL, 🧪 TEST LAB and 🛠️ ADMIN sections at the bottom), a clean order,
and the 📊┃dashboard channel. Give the bot Administrator for the run so it can see the private channels; if #graduates has no
webhook, it adds one and DMs you the link to save in meme-radar as `DISCORD_GRADUATES_WEBHOOK`. `audit.yml` (Server snapshot)
prints a read-only snapshot of the server. Matched by channel ID; webhooks keep working; safe to rerun.

## 🛠️ Server changes (the bot does them)
All Discord server changes go through the bot, not by hand. `server-change.yml` / `server_change.py`: action `delete`,
`rename` or `topic` on channels named without their emoji prefix (`weather-v3` → `🌡️-weather-v3`). Mode `plan` shows,
`apply` does. A name that matches no channel or several stops the run before anything changes, and core public channels
are never deleted. Private channels need the bot to have Administrator. New practice channels: see below.

## 🧪 New Kalshi practice channel
`practice-channel.yml` / `practice_channel.py`: mode `plan` shows, `apply` does. Creates the channel (default
`⭐-favorite-orders`) next to 🪤-resting-orders with the same category and permissions, adds a webhook, and **saves the
webhook straight into the repo's GitHub secrets** (input `repo`, secret name `secret`), then DMs the owner that it's done.
Hands-off since 2026-12-06: the bot role keeps **Manage Channels** and **Manage Webhooks** and has **View Channel** on the
private practice category, so no Administrator toggling. Saving needs a token with **Secrets: Read and write** on the
target repo (`SECRETS_TOKEN`, else `STARTER_TOKEN`); without one it falls back to DMing the link to save by hand.
The link never goes in the log.

## ✨ First impression (one-time) and 👋 welcome cards
- `setup.yml` / `setup.py`: mode `plan` shows, `apply` does (bot needs Administrator for a minute): uploads the house
  emoji pack (`brand/emoji`: oe_win, oe_loss, oe_buy, oe_sell, oe_whale, oe_paper, oe_hot, oe_logo), lets the bot post
  in #welcome, and posts + pins the 👋 Start here guide with a picture card (edited in place on reruns).
- `welcome.py` (hourly, after the dashboard): a branded welcome card in #welcome for each new member. Needs the bot's
  **Server Members Intent** (Developer Portal → Bot). First run only sets a starting point.

## 🏆 Pick'em rewards
`rewards.py`, called when a week's results post: 🏆 Week N Champ (moves to each week's winners), 🥇🥈🥉 season top 3
(gold, silver, bronze names) and 🔥 Hot Streak (above the weekly average three weeks running). Needs **Manage Roles** on
the bot. `PICKEM_REWARDS=off` turns it off. Failures never block the results post.

## 🤖 Personal assistant (private)

`assistant.py` runs your private **#my-assistant** channel (only you and the bot can see it). Talk to it like a person:
questions (Claude API + web search), reminders that ping you, to-dos, bills (pay links, paid/unpaid tracking), birthdays,
packages and notes. It also:

- reads your **Google Calendar** (secret iCal link, `assistant_cal.py`) and warns about clashes,
- reads **Gmail** read-only over IMAP with an app password (`assistant_mail.py`): bills, payment confirmations, shipping
  updates and appointments are added by themselves,
- posts a **7 AM briefing** and a **Sunday 6 PM week-ahead**,
- **nudges**: events and your teams' games 30 min ahead, hard-freeze warnings, National Weather Service alerts for
  Indiahoma, bills due tomorrow (6 PM) and bills with no payment seen the morning after,
- keeps a **long-term memory**: older chat is folded into a short summary instead of forgotten,
- **drafts emails** for you (e.g. "ask Complete Eye Care for an exam next week") and sends one from your Gmail only after
  you approve that exact draft: reply `✅` / `send` / `send 12`, or tap the ✅ reaction (`❌` / `cancel` drops it). A plain
  "yes" never sends. At most 10 a day; drafts expire after 48 hours; replies from people you emailed are always reported.

It never pays or buys anything and sends no email you haven't approved. Logins you paste in the channel (calendar link, Gmail address + app password,
Claude key) are saved as encrypted GitHub secrets (needs `SECRETS_TOKEN` or `STARTER_TOKEN` with Secrets: write) and your
message is deleted. Nothing personal lives in this public repo or its logs: your lists are in a JSON file attached to
the assistant's memory message inside the private channel. Optional variable `ASSISTANT_MODEL` (default `claude-sonnet-5-5`).

## 🏈 Fantasy football (private, #🏈┃fantasy-football)
`fantasy.py`, workflow **Fantasy football** (`fantasy.yml`), started every 15 minutes 7 AM–10 PM by the starter. Not
tied to any league: what the experts and the crowd say, checked against real usage. All free, no keys, no Odds API credits.
- **🏈 Waiver board** (Tuesday from 9 AM, once per NFL week): top 8 pickups ranked by how many outlets' waiver columns
  name them (found through Bing News, Google News and fantasy sites' feeds; only names are counted), Sleeper's
  most-added list, ESPN's roster % and its change, and usage from nflverse (snaps, targets, carries). Players rostered
  in 60%+ of ESPN leagues are never listed. Each pick gets a plain reason ("fills in for X (out)", "snaps 41% → 78%").
  **🔍 Under the radar**: usage jumping while few experts mention him yet.
- **🗓️ Fantasy playoff schedules** (with the board, until the fantasy final): easiest/toughest matchups by position for
  the playoff weeks (repo variable `FANTASY_PLAYOFF_WEEKS`, default 15,16,17), from points each defense has allowed.
- **🚨 Inactive alerts** (every game day, from 2 hours before each kickoff): fantasy-relevant players newly ruled
  Out/Doubtful with who's next up, plus game-time decisions in the first post of each kickoff slot.
- **Picture cards** (house style) on the waiver board and inactive alerts (`DISCORD_PICK_IMAGES`, default on; falls back to
  text), and both ping the **🔔 Fantasy Football** role. The bot creates that role once (mentionable) and gives it to
  the owner; when the channel goes public, add the role to Server Settings → Onboarding so members can pick it.
  `FANTASY_ROLE_ID` (repo variable) pings a different role instead.
- Modes (Actions → Fantasy football → Run workflow): `run` (default), `preview` (prints, posts nothing), `now` (post
  both boards now). Posts through `DISCORD_FANTASY_WEBHOOK` if set, otherwise the bot uses the channel's own webhook.

## 🛡️ Guard and weekly permission audit
Added 2026-12-17. `guard.py` runs inside the Whisk3y bot's community loop (about every 2 minutes):
- **Anti-nuke:** anyone but the owner, our bots and `GUARD_TRUSTED` who deletes 3+ channels/roles, bans/kicks 4+
  members or makes 3+ webhooks in 10 minutes loses their roles (a bot is kicked) and their new webhooks are deleted.
- **Raid lockdown:** 8+ joins in 10 minutes, mostly accounts under 7 days old, pauses invites and DMs for 1 hour.
- **🌱 Newcomer gate:** accounts under 7 days old can read but not post in 💬 COMMUNITY for 24 hours (#ask-whisk3y and
  #support still work). **🚩 Alt flags** in #mod-log.
- **👋 Welcome drip:** three tip DMs (about 1 hour, 3 days, 7 days after joining). "no dms" in #ask-whisk3y stops them.
- Repo variable `GUARD=off` turns every action off (it then only reports). Joins need the bot's Server Members Intent.

`perm_audit.py` runs after the restore check every Monday ~7:52 AM (started by the starter) and posts a 🔐 report to
#system-status: risky permissions, who has moderator power, changes since the last backup, and 💎 premium readiness
(Whop bot installed and above the premium role).
