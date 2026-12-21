# College basketball 2026-27 - daily scrape

Runs **every day on GitHub Actions** (no laptop needed): NJCAA, NAIA, NCAA, NCCAA.

| Where | What |
|---|---|
| `26-27 College Data/<COLLEGE>/Scraped Data/` | stats files (team_total + player records) |
| `26-27 College Data/<COLLEGE>/Teams List/` | team lists (`partial` / `none`) |
| `LATEST_ALERTS.txt` | `ALL CLEAR`, or CRITICAL/WARNING if a site changed structure / returned nothing |
| `LATEST_REPORT.txt` | old-vs-new comparison, incl. how many teams moved none -> partial per scraper |
| `VALIDATION.txt` | output of `validate_all.py` |
| `LAST_RUN_UTC.txt` | when the last run finished |

* Schedule: `.github/workflows/daily.yml` (08:00 UTC = 13:00 PKT). Run it by hand: Actions -> daily-scrape -> *Run workflow*.
* A CRITICAL alert makes the run fail, so GitHub e-mails the owner. The data of a CRITICAL scraper is **not** copied into `26-27 College Data`.
* **NAIA** reads PrestoSports' public S3 JSON files directly (URLs in `NAIA_Scraper/naia_s3_urls.json`) - no browser, no Cloudflare.
* **NWAC** is *not* run here: its pages are behind a Cloudflare Turnstile that needs a human-verified browser. Its files in `26-27 College Data/NWAC` are whatever was last produced locally.
* NCAA raw working files are kept gzipped in `NCAA_Scraper/state/` so each day only fetches new games.

## Pull the data to your machine
`python pull_from_github.py` downloads this repo and overwrites the local `26-27 College Data/` files of NAIA, NCAA, NJCAA, NCCAA and IWBF
(`--dry-run` to preview, `--backup` to keep old copies, `--only naia,ncaa` to limit). NWAC is not touched.
Needs only Python 3 - no login, the repo is public.

## NCAA team name aliases (client request) - do not remove

Sewanee is published as **`University of the South (Sewanee)`** (NCAA itself sends `University of the South`), in the NCAA
stats files and the NCAA team lists. The mapping is `NCAA_Scraper/team_name_aliases.json` (read by `ncaa_aliases.py`) and is
applied only when the output files are written (`ncaa_accumulation.py`, `pipeline/share_lists.py`); scraping and the
partial/none logic keep using NCAA's original name. Do not rename the team by hand or delete the alias file - the next daily
run would write the NCAA name back. To add another alias, add one `"<NCAA name>": "<published name>"` line to the JSON file.

## IWBF (wheelchair basketball) - own workflow, one worker per competition

`.github/workflows/iwbf-daily.yml` (08:30 UTC = 13:30 PKT) scrapes every 2026 IWBF competition (21 today, 22 file pairs: the Nations
Cup is split into men and women). Why a separate workflow: the site is paced (2.5 s per page), so one runner would need
a long time; instead each competition gets its own runner, in **waves: 8 workers, then 7, then the rest** (never all at once,
so the site's rate limit is respected). Details: `IWBF_Scraper/README.md`, `IWBF_Scraper/VERIFICATION.md`.

* Output: `26-27 College Data/IWBF/Scraped Data` + `Teams List` (one stats file and one team-list file per competition).
* Each worker restores its box-score cache from `IWBF_Scraper/state/<id>.json.gz`, so a normal day only downloads new games.
* The workers never push; one `collect` job commits the files and caches (no push races with `daily.yml`).
* A failed worker keeps that competition's previous files and makes the run fail (GitHub e-mail).
* Run by hand: Actions -> iwbf-daily -> *Run workflow* (optional `only` = comma list of competition ids).
* Locally: `python run_all.py --only iwbf` (same waves on one PC) or `python IWBF_Scraper/iwbf_scraper.py --verify`.
