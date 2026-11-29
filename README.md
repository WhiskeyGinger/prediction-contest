# Prediction Contest

Weekly NFL Pick'em in Discord. Each week the bot posts polls for the closest-spread games (closing at kickoff),
scores them from ESPN's final results, and posts the week winner and season leaderboard. Just for fun, no money.

Runs every 3 hours on GitHub Actions; no always-on hosting. Needs the `DISCORD_BOT_TOKEN` secret and a
`#prediction-contest` channel the bot can see, post in and read history in.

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
