# IWBF scraper (wheelchair basketball, all IWBF competitions of the season)

Client request (18 Dec 2026): the Team USA Wheelchair Basketball subscription needs the international (IWBF) games in
Scouting Reports, men and women.

**Scope (boss, 19 Dec 2026): ALL competitions of 2026 on the IWBF site (21 competitions), each with its own files.**
`python iwbf_scraper.py` runs all 21. Older years are available with `--since 0` (or `--since 2025`), they are not part of
the default run. The 21 competitions: Champions Cup, Champions Cup Final 4, EuroCup 1/2/3 and their Finals, EuroCup 4,
U25 Africa Championship, CBH Rechtsanwälte Nations Cup Cologne, Africa Championship men/women, Americas Parasouth Games
men/women, Repechage men/women, European Championship Division B men/women, World Championships men/women.

## Source
`https://hosted.dcd.shared.geniussports.com/IWBF/` is the IWBF's official statistics site (hosted by Genius Sports; linked
from iwbf.org). Plain HTML pages, no login, no captcha seen (18 Dec 2026). Run it from a normal connection, one copy at
a time. The scraper waits 2.5 s between pages.

Pages used (`<id>` = competition id):

| Page | Used for |
|---|---|
| `/?` (root) | list of all competitions (id, name, year) |
| `/en/competition/<id>/teams` | all national teams of the competition |
| `/en/competition/<id>/team/<team id>/schedule` | **all games of one team, with their match ids** (this is how every game is found) |
| `/en/competition/<id>/schedule?phaseName=<phase>` | match ids by phase. Merged in, but NOT complete (2026 men's Division B: 12 of 29 games). Phase names ("Mens Competition", "Women") also tell men from women |
| `/en/competition/<id>/team/<team id>` | not used: it only shows the last 5 results, without match ids |
| `/en/competition/<id>/match/<mid>/boxscore` | both teams' player rows + totals of one game (the data source) |
| `/en/competition/<id>/statistics/player` | full player names (box score has "A. BUDDE", this page has "Alexander BUDDE") and verification |
| `/en/competition/<id>/statistics/team` | verification only |

## How the data is built
1. Competitions are taken from the root page list (default: year >= 2026, every competition).
2. All match ids of the competition = union of every team's own schedule page and the competition schedule page. Every
   completed match: the box score is downloaded once and cached in `_cache/<competition id>.json` (saved every 10 games;
   a later run downloads only new games). `completeness` then checks that every game of every team's schedule has a box score.
3. Season totals are **added up from the box scores** (exact): per team (`team_total`) and per player (`player`).
   Players are joined by the site's **person id** (stored as `person_id`), so one player is one record.
4. **Empty box scores.** A team side with no minutes, no shots and no player rows in a game gets no GP and no stats for that
   game (the game counts in W/L only). If both sides are empty and the score is 20-0 it is a forfeit (`ForfeitWins` /
   `ForfeitLosses`), otherwise it is counted in `GamesWithoutBoxScore`. A player counts as having played with minutes > 0
   or any of points, shots, rebounds, assists, steals, blocks, turnovers (a lone foul at 0:00 is a bench player).
   A team with no stats at all gets `none` in the availability list and no stats record.
4b. **Men / women.** The site has no gender field. The name decides ("... for Men", "Women's ..."). Club events (Champions
   Cup, EuroCup, U25 Africa, ...) name no gender: their files get `gender: "unspecified"`. If one competition holds both
   (Nations Cup Cologne: Canada, Germany, Great Britain exist twice), the teams are grouped by who played whom and the
   group gender is read from the schedule phase ("Mens Competition", "Women"); that competition gets one file pair per gender
   (`..._men`, `..._women`).
5. `--verify` compares our numbers with the site's own `statistics/team` and `statistics/player` pages and prints every
   difference.

## Run
```
python iwbf_scraper.py --list                 # which competitions would be scraped
python iwbf_scraper.py                        # DEFAULT: all 2026 competitions
python iwbf_scraper.py --verify               # same, then compare with the site's own statistics pages
python iwbf_scraper.py --gender women         # men | women | unspecified
python iwbf_scraper.py --comp 50294,49027     # one or more competition ids
python iwbf_scraper.py --since 0              # every year since 2011 (168 competitions, many hours)
python iwbf_scraper.py --full                 # ignore the cache, download every box score again
```
Python 3.11+ with the standard library only (no extra packages, no browser). Duration: first run of the 21 competitions about 1 h
45 min (2.5 s per page); a second run is faster because finished box scores are cached.
(On this PC: `D:\Apps\Python\python.exe iwbf_scraper.py`.)

## Output (`data/`, copied to `26-27 College Data/IWBF/Scraped Data` and `.../Teams List`)
Every run copies the files into the shared college folder (like USCAA/NWAC); `--no-sync` skips the copy.
One pair of files per competition (and per gender when a competition holds both), named `<competition id>_<name>`:

* `iwbf_team_stats_<id>_<name>.json`: `team_total` (Name "Season Totals") + one `player` record per player.
* `iwbf_team_availability_<id>_<name>.json`: `[{"team_name", "data_availablity": "partial" | "none"}]` (the team list)

2026 run: 22 file pairs (21 competitions, Nations Cup split into men and women), 184 teams, 1,872 players.

Record layout = NWAC/USCAA layout (`team_id`, `team_name`, `record_type`, `Name`, `GP`, per-game and total stats,
`Per_40`, `Per_32`). Differences:

* `team_id` is the site's team id inside the competition; `person_id` on players.
* `classification` (players): IWBF class points of the player (1.0 to 4.5, "SC" in the box score).
* `W`, `L`, `PtsAgainst`, `ForfeitWins`, `ForfeitLosses`, `GamesWithoutBoxScore` on `team_total`.
* Team `Reb` and `TO` are the team totals of the box score and include **team rebounds / team turnovers** that no player
  owns, so they are higher than the sum of the players. Points, shots, assists, steals, blocks and fouls add up exactly.
* `competition`, `competition_id`, `season`, `gender` on every record.
* `GS` and `DQ` are `null` (not published). `Min` is in minutes (decimal).
* Team `MPG` is 0.0 (NWAC convention).
* Names with accents are stored as the site writes them (UTF-8).

## Verification done (19 Dec 2026)
See `VERIFICATION.md`.
Not done yet: Pinecone namespaces and upsert, `run_all.py` / `validate_all.py` integration, a daily schedule. The client said:
first build the scraper and verify everything.

## Known limits
* Only completed games with a box score are counted. A game without box score is logged as "not usable yet" and retried
  on the next run.
* Season totals are per competition (no combined career file); the same player has the same `person_id` across events.
* The IWBF site does not publish the Paralympic Games; they are not covered.
* Some games have incomplete minutes (Ireland women: players add up to 184 min per game, 200 expected). That is the
  source data.
* `classification` is `null` for a player whose class the box score leaves empty.
* U25 Africa Championship: the site has team box score totals only, no player rows: 4 team records, no players.
* In some games the team totals row differs a little from the sum of its player rows (source data: Galatasaray 2 pts,
  Egypt 9 pts, ...). Team numbers use the totals row, player numbers the player rows.
* Club events (no gender in the source) cannot be split into men and women.
* The competition `schedule` page can leave out rounds; the scraper does not rely on it (see "How the data is built").
