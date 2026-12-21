# IWBF scraper: verification (19 Dec 2026)

Scope: all 21 competitions of 2026 (22 file pairs: the Nations Cup Cologne is split into men and women).
Method: totals are summed from the box scores and compared with the site's own `statistics/team` and `statistics/player`
pages (`python iwbf_scraper.py --verify`). Players are matched by person id.

Result: 20 of 22 file pairs have **0 differences** against the site (this includes World Championships men and women,
European Championship Division B men and women, Repechage, Parasouth, Champions Cup, all EuroCups and the Nations Cup).
The two with differences:

| Competition | Differences | Reason |
|---|---|---|
| Africa Championship for Men | 6: Abdelrahman IBRAHIM (MPG, RPG, PPG, APG, FT%) and Egypt PPG (48.2 site, 49.7 here) | The site counts the player in 3 games, we in 2: of his 6 listed games 4 are 0:00 with no stats; the site includes one of them. Cannot be reproduced by a rule |
| Africa Championship for Women | 4 percentage cells: KITUKU 3P%, OUMA FG%, WABWIRE FT% and 3P% | The source's own percentage cell in one game box score does not match its makes/attempts (for example 3P% 100.0 with 0 attempts). We recompute from makes and attempts |

Also "explained", shown as info in the log: Euro Championship Division B men, Bulgaria and Croatia (PPG, STPG, BLKPG): the
game Croatia 54-46 Bulgaria has an empty box score; the site divides by a games count that includes it, we leave it out of GP.

Internal checks on all 22 stats files: no duplicate (team_id, record_type, Name); every availability file matches its stats
file (`partial` = has stats, `none` = none); team points = 2 x FGM + 3PM + FTM; GP + games without box score + forfeits = W + L;
player points, shots, assists, steals, blocks and fouls add up to the team total, except for these source-data cases:
Galatasaray (Champions Cup, 2 pts in one game), Egypt (Africa men, 9 pts in one game), Elan Chalon (1 foul), Pilatus Dragons
(2 FGA) and the U25 Africa Championship (the site has team totals only, no player rows). Team `Reb` and `TO` include team
rebounds and team turnovers.

Completeness: for every team of every competition, every game on the team's own schedule page has a box score in our data
(the competition schedule page alone misses games, for example 17 of 29 at the 2026 men's Division B).

Fixed on the way: (1) group games missing from the competition schedule page, found through the team schedule pages;
(2) a game where only one team's box score is filled in (TSK Rehab, EuroCup 3 Final): the empty side gets no GP, the other side
keeps its stats; (3) a competition with men's and women's teams of the same country (Nations Cup) was mixed into one file, now
split; (4) players with a lone foul at 0:00 are no longer counted as having played; (5) wrongly decoded competition name.

Not done (by request): Pinecone namespaces and upsert, `run_all.py` / `validate_all.py` integration, a daily schedule.
Older years (before 2026) are available with `--since 0` and were only spot-checked (2011 European Championship Division A men:
players match, 15 small per-game average differences because old games have no minutes).
