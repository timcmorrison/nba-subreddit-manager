# NBA Team Subreddit Manager

<img src="./img/repo/nba-reddit.png" alt="NBA Reddit Logo" align="right" width=100>

Automatically update a subreddit's sidebar with useful information about your favorite team. Originally made for [r/NBASpurs](https://reddit.com/r/NBASpurs).

> **Status:** Reddit is ending public API access in March 2027. This bot will
> be replaced by a Reddit Developer Platform app, and this repo will no longer
> be updated after that.

### Current Features

* Updates both new and old Reddit
* Creates Markdown tables containing the team's schedule, standings, and roster
* Can be automated using GitHub Actions or deployed on your own machine

## How it works

Every 30 minutes, the bot pulls the team's roster, conference standings, and
schedule from [Basketball-Reference](https://www.basketball-reference.com),
then:

* **Old Reddit:** writes the tables into the sidebar between two invisible
  markers, `[](#bot-start)` and `[](#bot-end)`. Anything outside the markers
  is left alone, so moderators can add their own content above or below.
* **New Reddit:** updates the "Roster" and "Standings" text widgets, and
  creates a "Schedule" calendar widget from a Google Calendar.

Nothing is edited if the tables haven't changed.

## GitHub Actions setup

Add these under **Settings → Secrets and variables → Actions**:

| Secret | Value |
| --- | --- |
| `TEAM` | Team nickname, e.g. `spurs` |
| `SUBREDDIT` | Subreddit name without `r/` |
| `CALENDAR` | Google Calendar ID for the schedule widget |
| `SCHEDULE`, `STANDINGS`, `ROSTER` | Widget header colors, e.g. `#000000` |
| `CLIENT_ID`, `CLIENT_SECRET` | From the bot's Reddit app |
| `USERNAME`, `PASSWORD` | The bot account's login |
| `USER_AGENT` | e.g. `r/NBASpurs sidebar bot` |

The bot account must be a moderator of the subreddit with the **Config** and
**Wiki** permissions. To run it outside the schedule, use **Actions → run
main.py → Run workflow**.
