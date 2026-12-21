"""IWBF wheelchair basketball scraper (every competition of 2026, men + women) -> NWAC-format JSON.

Scope (boss, 19 Dec 2026): ALL 2026 competitions on the IWBF site (21), each with its own stats and team-list files.
Older years: --since 0 (not part of the default run). Details: README.md, VERIFICATION.md.

Source: https://hosted.dcd.shared.geniussports.com/IWBF/  (the IWBF's official statistics site, hosted by Genius Sports)
Plain HTML pages, no captcha seen. Requests are paced (PACE seconds) and finished games are cached, so a later run only
downloads games that are new.

How the data is built
  1. The root page lists every competition (id, name, year); those of year >= --since (default 2026) are scraped.
  2. For each competition: /teams -> all teams; /team/<id>/schedule of every team -> ALL match ids (the competition
     schedule page leaves out whole rounds); /schedule?phaseName=<phase> is read too and merged.
  3. For each COMPLETED match: /match/<id>/boxscore -> both teams' player rows (minutes, shooting, rebounds, ...).
  4. Season totals are ADDED UP from the box scores (exact), per team and per player. The site's own
     /statistics/team and /statistics/player pages are used only to VERIFY the result (--verify).
  5. Men / women: the name decides, else the schedule phase ("Mens Competition", "Women"), else gender = "unspecified".

  python iwbf_scraper.py                       # all 2026 competitions
  python iwbf_scraper.py --verify              # then compare with the site's team/player statistics pages
  python iwbf_scraper.py --comp 49027,50294    # chosen competition ids
  python iwbf_scraper.py --since 0             # every year
  python iwbf_scraper.py --gender women        # men | women | unspecified
  python iwbf_scraper.py --no-sync             # do not copy into 26-27 College Data/IWBF
  python iwbf_scraper.py --list                # only list the competitions that would be scraped

Output (IWBF_Scraper/data/, copied to 26-27 College Data/IWBF/{Scraped Data, Teams List}), one pair of files per competition (and gender): <competition id>_<name>
  iwbf_team_stats_<id>_<name>.json          team_total + player records (NWAC/USCAA record layout)
  iwbf_team_availability_<id>_<name>.json   [{team_name, data_availablity}]  (partial | none)
Extra fields on every record: competition, competition_id, season, gender, country_code;
players also carry `classification` (the IWBF class points of the player, "SC" in the box score);
team_total also carries W, L, PtsAgainst, ForfeitWins, ForfeitLosses, GamesWithoutBoxScore.
"""
import argparse, datetime as dt, glob, json, shutil, os, re, sys, time, urllib.parse, urllib.request
from html import unescape

BASE = "https://hosted.dcd.shared.geniussports.com/IWBF"
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
CACHE = os.path.join(HERE, "_cache")
DATA_ROOT = os.path.join(os.path.dirname(HERE), "26-27 College Data", "IWBF")   # same layout as USCAA / NWAC
PACE = 2.5                                  # seconds between page loads (polite)
UA = "Mozilla/5.0 (compatible; college-data-research)"

DEFAULT_SINCE = 2026                # boss, 19 Dec 2026: ALL 2026 competitions on the IWBF site, each with its own files (--since 0 = every year)


try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def log(m):
    print(f"{dt.datetime.now():%H:%M:%S} {m}", flush=True)


# ------------------------------------------------------------------ http
_last = [0.0]


def get(url, tries=4):
    for k in range(tries):
        wait = PACE - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read().decode("utf-8", "ignore")
            _last[0] = time.time()
            return data
        except Exception as e:
            _last[0] = time.time()
            if "404" in str(e):
                raise
            log(f"  fetch problem ({str(e)[:70]}) - retry {k + 1}/{tries} after a pause")
            time.sleep(10 * (k + 1))
    raise RuntimeError(f"could not load {url}")


def txt(x):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", x))).strip()


# ------------------------------------------------------------------ competitions
def slug(s):
    s = re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")
    return s[:70]


def list_competitions():
    """EVERY competition on the root page. -> [{id, name, year, gender, tag}]
    gender: men | women | unspecified (the site gives no gender and the name says neither, e.g. Champions Cup / EuroCup club events)."""
    html = get(f"{BASE}/?")
    rows = re.findall(r"competition/(\d+)/'\s*,\s*'([^']*)'\s*,\s*(?:\d+\s*,\s*)?'(\d{4})'", html)
    out, seen = [], set()
    for cid, name, y in rows:
        if cid in seen:
            continue
        seen.add(cid)
        name = txt(name) or f"Competition {cid}"
        try:
            name = name.encode("latin-1").decode("utf-8")      # the root page script text arrives double-encoded (RechtsanwÃ¤lte)
        except Exception:
            pass
        m = re.match(r"\s*(\d{4})", name)
        year = int(m.group(1)) if m else int(y)
        gender = ("women" if re.search(r"women", name, re.I) else "men" if re.search(r"\bmen", name, re.I) else "unspecified")
        c = {"id": cid, "name": name, "year": year, "gender": gender}
        c["tag"] = f"{cid}_{slug(name)}_{year}" if str(year) not in name else f"{cid}_{slug(name)}"
        out.append(c)
    out.sort(key=lambda c: (-c["year"], int(c["id"])))
    return out


def comp_tag(c):
    return c["tag"]


def comp_phases(cid):
    h = get(f"{BASE}/en/competition/{cid}/schedule")
    return sorted(set(unescape(p) for p in re.findall(r"phaseName=([^&\"]+)&", h))), h


def comp_matches(cid):
    """-> (match ids, {match_id: phase name}) from the schedule page of every phase."""
    phases, first = comp_phases(cid)
    ids, phase_of = [], {}
    for ph, h in [("", first)] + [(ph, get(f"{BASE}/en/competition/{cid}/schedule?phaseName={urllib.parse.quote(ph)}")) for ph in phases]:
        for i in re.findall(r"match/(\d+)/summary", h):
            if i not in ids:
                ids.append(i)
            if ph:
                phase_of[i] = ph
    return ids, phase_of, phases


def phase_gender(ph):
    """'Mens Competition' -> men, 'Women' -> women, anything else (Finals, Group A ...) -> None."""
    if re.search(r"women|female|ladies", ph or "", re.I):
        return "women"
    if re.search(r"\bmen'?s?\b|\bmale\b", ph or "", re.I):
        return "men"
    return None


def comp_teams(cid):
    """-> {team_id: name} of every national team in the competition."""
    h = get(f"{BASE}/en/competition/{cid}/teams")
    teams = {}
    for tid, name in re.findall(r'competition/%s/team/(\d+)\?"[^>]*>\s*(?:<[^>]+>\s*)*([^<]{2,60})<' % cid, h):
        name = txt(name)
        if name and not name.lower().startswith(("view", "http")):
            teams.setdefault(tid, name)
    return teams


# ------------------------------------------------------------------ box score
def num(s, default=0.0):
    s = (s or "").strip().replace("&nbsp;", "")
    if s in ("", "-"):
        return default
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return default


def mins_to_min(s):
    """'12:20' -> 12.33 minutes"""
    m = re.match(r"^\s*(\d+):(\d{1,2})\s*$", s or "")
    return int(m.group(1)) + int(m.group(2)) / 60.0 if m else num(s)


COLS = ["No", "Player", "SC", "Mins", "Pts", "FGM", "FGA", "FG%", "2PM", "2PA", "2P%", "3PM", "3PA", "3P%",
        "FTM", "FTA", "FT%", "OFF", "DEF", "REB", "AST", "STL", "BLK", "TO", "PF"]


def parse_boxscore(html):
    """-> {status, date, venue, teams:[{name, team_id, score, players:[...], totals:{...}}] (home first, away second)}"""
    if "boxscore smallstats" not in html:
        raise RuntimeError("box score block not found")
    head = html[: html.find("boxscore smallstats")]
    names = re.findall(r'<span class="name"><a href="[^"]*?/team/(\d+)\?"[^>]*>([^<]*)</a></span>', head)
    scores = [int(num(s)) for s in re.findall(r'<div class="score">\s*([\d.]+)\s*</div>', head)]
    date = re.search(r'<div class="match-time">.*?<span>([^<]*)</span>', head, re.S)
    venue = re.search(r'<div class="match-venue">.*?<span>([^<]*)</span>', head, re.S)
    when = re.search(r"On (\d{4}-\d{2}-\d{2})", head)
    body = html[html.find("boxscore smallstats"):]
    # team blocks: <a ...team/<id>?"> <h4>Name</h4> </a> <div class="table-wrap"> <table>...
    teams = []
    for tid, tname, tbl in re.findall(r'team/(\d+)\?">\s*<h4>([^<]*)</h4>\s*</a>\s*<div class="table-wrap">\s*(<table.*?</table>)', body, re.S):
        players, totals = [], None
        for r in re.findall(r"<tr[^>]*>.*?</tr>", tbl, re.S):
            c = [txt(x) for x in re.findall(r"<t[dh][^>]*>.*?</t[dh]>", r, re.S)]
            if len(c) < len(COLS) or c[0] == "No" or "<td" not in r:
                continue
            d = dict(zip(COLS, c))
            pm = re.search(r"/person/(\d+)", r)
            d["pid"] = pm.group(1) if pm else None
            if d["No"].lower().startswith("total"):
                totals = d
            else:
                players.append(d)
        teams.append({"team_id": tid, "name": txt(tname), "players": players, "totals": totals})
    if len(teams) != 2:
        raise RuntimeError(f"expected 2 team tables, found {len(teams)}")
    for t, s in zip(teams, scores[:2]):
        t["score"] = s
    status = "complete" if all(t["totals"] for t in teams) and all(t.get("score") is not None for t in teams) and len(scores) >= 2 else "incomplete"
    return {"status": status, "date": when.group(1) if when else None,
            "time_text": txt(date.group(1)) if date else None, "venue": txt(venue.group(1)) if venue else None,
            "teams": teams}


def played(p, minutes_kept=False):
    """A player has played when he has minutes, or a counted stat (a lone foul with 0:00 minutes is a bench player: the
    site does not count that game either). minutes_kept is kept only for the call sites."""
    return mins_to_min(p["Mins"]) > 0 or any(num(p[k]) > 0 for k in ("Pts", "FGA", "FTA", "REB", "AST", "STL", "BLK", "TO"))


def minutes_kept(t):
    return any(mins_to_min(p["Mins"]) > 0 for p in t["players"])


# ------------------------------------------------------------------ accumulation
def blank():
    return dict(GP=0, Min=0.0, Pts=0, FGM=0, FGA=0, TPM=0, TPA=0, FTM=0, FTA=0, OReb=0, DReb=0, Reb=0, Ast=0, Stl=0,
                Blk=0, TO=0, PF=0)


def add(a, row, gp=1):
    a["GP"] += gp
    a["Min"] += mins_to_min(row["Mins"]) if row.get("Mins") not in (None, "", "&nbsp;") else 0.0
    for k, col in (("Pts", "Pts"), ("FGM", "FGM"), ("FGA", "FGA"), ("TPM", "3PM"), ("TPA", "3PA"), ("FTM", "FTM"),
                   ("FTA", "FTA"), ("OReb", "OFF"), ("DReb", "DEF"), ("Reb", "REB"), ("Ast", "AST"), ("Stl", "STL"),
                   ("Blk", "BLK"), ("TO", "TO"), ("PF", "PF")):
        a[k] += int(num(row.get(col)))


def pct(m, a):
    return round(m / a * 100, 1) if a > 0 else 0.0


def ratio(a, b):
    return round(a / b, 2) if b > 0 else 0.0


def record(meta, team_id, team_name, rtype, name, a, total_games=None, extra=None):
    gp = a["GP"]
    g = gp if gp > 0 else 1
    r = {"team_id": team_id, "team_name": team_name, "record_type": rtype, "Name": name, "GP": gp}
    if total_games is not None:
        r["TotalGamesChecked"] = total_games
    two_m, two_a = a["FGM"] - a["TPM"], a["FGA"] - a["TPA"]
    mn = round(a["Min"], 1)
    r.update({
        "GS": None,                                             # starters are not published on the site
        "MPG": round(a["Min"] / g, 1) if rtype == "player" else 0.0,
        "PPG": round(a["Pts"] / g, 1),
        "DEFR": round(a["DReb"] / g, 1), "OFFR": round(a["OReb"] / g, 1), "RPG": round(a["Reb"] / g, 1),
        "APG": round(a["Ast"] / g, 1), "SPG": round(a["Stl"] / g, 1), "BPG": round(a["Blk"] / g, 1),
        "TPG": round(a["TO"] / g, 1), "PFPG": round(a["PF"] / g, 1),
        "Min": mn, "Pts": a["Pts"],
        "FGM": a["FGM"], "FGA": a["FGA"], "FG%": pct(a["FGM"], a["FGA"]),
        "PPS": round(a["Pts"] / a["FGA"], 1) if a["FGA"] > 0 else 0.0,
        "AFG%": pct(a["FGM"] + 0.5 * a["TPM"], a["FGA"]),
        "3PM": a["TPM"], "3PA": a["TPA"], "3P%": pct(a["TPM"], a["TPA"]),
        "FTM": a["FTM"], "FTA": a["FTA"], "FT%": pct(a["FTM"], a["FTA"]),
        "2FGM": two_m, "2FGA": two_a, "2FG%": pct(two_m, two_a),
        "OReb": a["OReb"], "DReb": a["DReb"], "Reb": a["Reb"], "Ast": a["Ast"], "Stl": a["Stl"],
        "Blk": a["Blk"], "TO": a["TO"], "PF": a["PF"], "DQ": None,
        "Ast:TO": ratio(a["Ast"], a["TO"]), "Stl:TO": ratio(a["Stl"], a["TO"]),
        "Stl:PF": ratio(a["Stl"], a["PF"]), "Blk:PF": ratio(a["Blk"], a["PF"]),
    })
    for x in (40, 32):
        r[f"Per_{x}"] = ({k: round(a[k] / a["Min"] * x, 1) for k in ("Pts", "Reb", "Ast", "Stl", "Blk")}
                         if a["Min"] > 0 else None)
    r.update(meta)
    if extra:
        r.update(extra)
    return r


def norm_name(n):
    return re.sub(r"\s+", " ", (n or "").replace("\xa0", " ")).strip().rstrip(".")


def build_records(comp, matches, team_names, fullnames=None):
    """matches = list of parsed COMPLETE box scores. -> (stats records, availability list)"""
    meta_base = {"competition": comp["name"], "competition_id": comp["id"], "season": str(comp["year"]),
                 "gender": comp["gender"]}
    teams = {}
    for m in matches:
        a, b = m["teams"]
        # A side whose box score is empty (no minutes, no shots, no player rows) gets no GP and no stats for that game; the
        # game counts in W/L only. If BOTH sides are empty and the score is 20-0 it is a forfeit (walkover).
        empty = {id(t): num(t["totals"].get("FGA")) == 0 and not any(played(p, minutes_kept(t)) for p in t["players"]) for t in (a, b)}
        for t, o in ((a, b), (b, a)):
            T = teams.setdefault(t["team_id"], {"name": t["name"], "tot": blank(), "players": {}, "W": 0, "L": 0, "PA": 0,
                                                "FW": 0, "FL": 0, "NB": 0})
            T["name"] = t["name"]
            if empty[id(t)]:
                T["W" if t["score"] > o["score"] else "L"] += 1
                if all(empty.values()) and min(a["score"], b["score"]) == 0 and max(a["score"], b["score"]) == 20:   # walkover
                    T["FW" if t["score"] > o["score"] else "FL"] += 1
                else:
                    T["NB"] += 1
                continue
            row = dict(t["totals"])
            row["Mins"] = None                     # team minutes are not meaningful (5 on court x 40)
            add(T["tot"], row)
            T["PA"] += o["score"]
            T["W" if t["score"] > o["score"] else "L"] += 1
            for p in t["players"]:
                if not played(p, minutes_kept(t)):
                    continue
                key = p.get("pid") or norm_name(p["Player"])
                P = T["players"].setdefault(key, {"a": blank(), "sc": [], "pid": p.get("pid"),
                                                  "short": norm_name(p["Player"])})
                add(P["a"], p)
                if re.fullmatch(r"\d+(\.\d+)?", p["SC"] or ""):      # older events: odd values like "3/0" -> left out
                    P["sc"].append(p["SC"])
    out, avail = [], []
    for tid, T in sorted(teams.items(), key=lambda kv: kv[1]["name"].lower()):
        if T["tot"]["GP"] == 0:                       # only forfeits so far: no stats to show
            continue
        meta = dict(meta_base, country_code=None)
        out.append(record(meta, tid, T["name"], "team_total", "Season Totals", T["tot"], total_games=T["tot"]["GP"],
                          extra={"W": T["W"], "L": T["L"], "PtsAgainst": T["PA"], "ForfeitWins": T["FW"],
                                 "ForfeitLosses": T["FL"], "GamesWithoutBoxScore": T["NB"]}))
        plist = [(norm_name((fullnames or {}).get(P["pid"]) or P["short"]), P) for P in T["players"].values()]
        for pname, P in sorted(plist, key=lambda x: x[0].lower()):
            sc = sorted(set(P["sc"]), key=float)
            out.append(record(meta, tid, T["name"], "player", pname, P["a"],
                              extra={"person_id": P["pid"], "classification": float(sc[-1]) if sc else None}))
        avail.append({"team_name": T["name"], "data_availablity": "partial"})
    have = {a["team_name"] for a in avail}
    for tid, name in team_names.items():
        if name not in have:
            avail.append({"team_name": name, "data_availablity": "none"})
    avail.sort(key=lambda a: a["team_name"].lower())
    return out, avail


def comp_team_matches(cid, teams):
    """Every game of every team, from the team's own schedule page: {team_name: [match_id, ...]}.
    (The competition schedule page leaves out whole rounds, e.g. the group games of the 2026 men's Division B; the team
    schedule pages list all of a team's games with their match ids.)"""
    out = {}
    for tid, name in teams.items():
        h = get(f"{BASE}/en/competition/{cid}/team/{tid}/schedule")
        out[tid] = list(dict.fromkeys(re.findall(r"match/(\d+)/summary", h)))
    return out


def completeness(done, team_matches, team_names):
    """Each team's schedule must be fully covered by the box scores we hold. -> number of teams that are not."""
    ids = {m["id"] for m in done}
    bad = 0
    for tid, mids in team_matches.items():
        name = team_names.get(tid, tid)
        miss = [m for m in mids if m not in ids]
        if miss:
            bad += 1
            log(f"  !! COMPLETENESS {name}: schedule lists {len(mids)} games, box score missing for {miss}")
    log(f"  completeness: every game on every team's schedule is in our data ({sum(len(v) for v in team_matches.values())} "
        f"team-games)" if not bad else f"  completeness: {bad} team(s) have games without a box score")
    return bad


def comp_fullnames(cid):
    """{person_id: 'Firstname SURNAME'} from the site's player statistics page (the box score only has 'F. SURNAME')."""
    try:
        h = get(f"{BASE}/en/competition/{cid}/statistics/player")
    except Exception:
        return {}
    return {pid: txt(n) for pid, n in re.findall(r'/person/(\d+)\?"[^>]*>([^<]+)</a>', h)}


# ------------------------------------------------------------------ cache + run
def load_cache(cid):
    try:
        with open(os.path.join(CACHE, f"{cid}.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def save_cache(cid, d):
    os.makedirs(CACHE, exist_ok=True)
    p = os.path.join(CACHE, f"{cid}.json")
    with open(p + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False)
    os.replace(p + ".tmp", p)


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=4, ensure_ascii=False)
    os.replace(path + ".tmp", path)


def scrape_competition(comp, full=False):
    cid = comp["id"]
    log(f"=== {comp['name']} (id {cid}) ===")
    team_names = comp_teams(cid)
    team_matches = comp_team_matches(cid, team_names)
    sched_ids, phase_of, phases = comp_matches(cid)
    ids = list(dict.fromkeys(sched_ids + [m for v in team_matches.values() for m in v]))
    log(f"teams: {len(team_names)}; games found: {len(ids)} (schedule page {len(sched_ids)}, union with the team schedules)")
    cache = {} if full else load_cache(cid)
    new = 0
    for i, mid in enumerate(ids, 1):
        if mid in cache and cache[mid].get("status") == "complete":
            continue
        try:
            bs = parse_boxscore(get(f"{BASE}/en/competition/{cid}/match/{mid}/boxscore"))
        except Exception as e:
            log(f"  match {mid}: not usable yet ({str(e)[:70]})")
            continue
        if bs["status"] == "complete":
            bs["id"] = mid
            cache[mid] = bs
            new += 1
            if new % 10 == 0:
                save_cache(cid, cache)                  # progress is kept if the run is stopped
            a, b = bs["teams"]
            log(f"  [{i}/{len(ids)}] {a['name']} {a['score']} - {b['score']} {b['name']} ({bs['date']})")
        else:
            log(f"  [{i}/{len(ids)}] match {mid}: not finished / no box score yet")
    cache.pop("_no", None)
    save_cache(cid, cache)
    done = []
    for m in ids:
        if m in cache and cache[m].get("status") == "complete":
            cache[m]["id"] = m
            done.append(cache[m])
    log(f"complete games: {len(done)} of {len(ids)} ({new} new this run)")
    completeness(done, team_matches, team_names)
    # ---- men / women: the site has no gender field. Games between the same teams form groups; a group is men or women when
    # the schedule phase of its games says so ("Mens Competition", "Women"), else the competition name decides, else unspecified.
    parent = {}
    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for m in done:
        a_, b_ = m["teams"]
        parent[find(a_["team_id"])] = find(b_["team_id"])
    votes = {}
    for m in done:
        g = phase_gender(phase_of.get(m["id"]))
        if g:
            votes.setdefault(find(m["teams"][0]["team_id"]), []).append(g)
    default = comp["gender"] if comp["gender"] in ("men", "women") else "unspecified"
    # a phase called "Women" whose games are not listed on the schedule page: the one gender that no group got yet is that one
    seen = {g for v in votes.values() for g in v}
    open_g = {phase_gender(ph) for ph in phases} - {None} - seen
    comps_ = {find(tid) for tid in parent}
    if default == "unspecified" and len(open_g) == 1 and len([r for r in comps_ if r not in votes]) == 1:
        default = next(iter(open_g))
    def team_gender(tid):
        v = votes.get(find(tid)) if tid in parent else None
        return max(set(v), key=v.count) if v else default
    groups = {}
    for tid in team_names:
        groups.setdefault(team_gender(tid), set()).add(tid)
    for m in done:
        for t_ in m["teams"]:
            groups.setdefault(team_gender(t_["team_id"]), set()).add(t_["team_id"])
    fullnames = comp_fullnames(cid)
    out = []
    for g in sorted(groups):
        tids = groups[g]
        sub = [m for m in done if m["teams"][0]["team_id"] in tids]
        names = {tid: n for tid, n in team_names.items() if tid in tids}
        variant = dict(comp, gender=g, tag=comp["tag"] if len(groups) == 1 else f"{comp['tag']}_{g}")
        stats, avail = build_records(variant, sub, names, fullnames)
        out.append((variant, stats, avail))
        if len(groups) > 1:
            log(f"  split by gender: {g}: {len(names)} teams, {len(sub)} games")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", type=int, default=DEFAULT_SINCE, help="only competitions of this year or later (default: 2026)")
    ap.add_argument("--gender", choices=["men", "women", "unspecified"])
    ap.add_argument("--comp", help="one competition id (or several, comma separated)")
    ap.add_argument("--full", action="store_true", help="ignore the cache and download every box score again")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--plan", action="store_true",
                    help="print the competitions split into worker waves as JSON (8, then 7, then the rest) and exit")
    ap.add_argument("--no-sync", action="store_true", help="do not copy the files into 26-27 College Data/IWBF")
    ap.add_argument("--verify", action="store_true", help="compare the result with the site's own statistics pages")
    a = ap.parse_args()
    want = set(a.comp.split(",")) if a.comp else None
    comps = [c for c in list_competitions()
             if c["year"] >= a.since and (not a.gender or c["gender"] == a.gender) and (not want or c["id"] in want)]
    log(f"{len(comps)} competitions")
    if a.plan:
        ids = [c["id"] for c in comps]
        waves = [ids[:8], ids[8:15], ids[15:]]          # 8 workers, then 7, then 7 (all the rest): rate limit friendly
        print(json.dumps({"w1": waves[0], "w2": waves[1], "w3": waves[2]}))
        return
    if a.list:
        for c in comps:
            print(c["id"], c["year"], c["gender"], c["name"])
        return
    failed = 0
    for c in comps:
        try:
            variants = scrape_competition(c, a.full)
        except Exception as e:
            log(f"  !! {c['name']}: FAILED - {e}")
            failed += 1
            continue
        for folder in ((DATA,) if a.no_sync else (DATA, os.path.join(DATA_ROOT, "Scraped Data"), os.path.join(DATA_ROOT, "Teams List"))):
            for old in glob.glob(os.path.join(folder, f"iwbf_team_*_{c['id']}_*.json")):    # files of an earlier split of this competition
                os.remove(old)
        for v, stats, avail in variants:
            sp = os.path.join(DATA, f"iwbf_team_stats_{v['tag']}.json")
            ap_ = os.path.join(DATA, f"iwbf_team_availability_{v['tag']}.json")
            write_json(sp, stats)
            write_json(ap_, avail)
            if not a.no_sync:
                for src, sub in ((sp, "Scraped Data"), (ap_, "Teams List")):
                    d = os.path.join(DATA_ROOT, sub)
                    os.makedirs(d, exist_ok=True)
                    shutil.copy2(src, os.path.join(d, os.path.basename(src)))
            nt = sum(r["record_type"] == "team_total" for r in stats)
            log(f"{c['name']} [{v['gender']}]: wrote {len(stats)} records ({nt} teams) -> {sp}")
        if a.verify:
            verify(c, [r for _v, s_, _a in variants for r in s_])
    sys.exit(1 if failed else 0)


# ------------------------------------------------------------------ verification against the site's own pages
def table_rows(html):
    out = []
    for tb in re.findall(r"<table.*?</table>", html, re.S):
        heads = [txt(h) for h in re.findall(r"<th[^>]*>.*?</th>", tb, re.S)]
        rows = [[txt(c) for c in re.findall(r"<td[^>]*>.*?</td>", r, re.S)] for r in re.findall(r"<tr[^>]*>.*?</tr>", tb, re.S)]
        out.append((heads, [r for r in rows if r]))
    return out


def player_rows(html):
    """[(headers, cells, person_id)] of the player statistics table."""
    out = []
    for tb in re.findall(r"<table.*?</table>", html, re.S):
        heads = [txt(h) for h in re.findall(r"<th[^>]*>.*?</th>", tb, re.S)]
        if "Player" not in heads:
            continue
        for r in re.findall(r"<tr[^>]*>.*?</tr>", tb, re.S):
            c = [txt(x) for x in re.findall(r"<td[^>]*>.*?</td>", r, re.S)]
            m = re.search(r"/person/(\d+)", r)
            if c and m:
                out.append((heads, c, m.group(1)))
    return out


def verify(comp, stats):
    """Compare our totals with /statistics/team and /statistics/player of the site. Prints every difference."""
    cid = comp["id"]
    log(f"--- verify {comp['name']} against the site's statistics pages ---")
    teams = {}
    for r in stats:
        if r["record_type"] == "team_total":
            teams.setdefault(r["team_name"], []).append(r)      # same name twice = men's and women's team of one event
    bad = 0
    try:
        for heads, rows in table_rows(get(f"{BASE}/en/competition/{cid}/statistics/team")):
            for r in rows:
                cands = teams.get(r[0])
                if not cands:
                    log(f"  team page has '{r[0]}' which we do not have"); bad += 1
                    continue
                d = dict(zip(heads, r))
                t = cands[0]
                if len(cands) > 1:                              # pick the team of that name that fits this row best
                    t = min(cands, key=lambda c_: abs(num(d.get("PPG", d.get("FGM", "0"))) - num(str(c_["PPG"] if "PPG" in d else c_["FGM"]))))
                chk = {"PPG": t["PPG"], "FGM": t["FGM"], "FGA": t["FGA"], "FTM": t["FTM"], "FTA": t["FTA"],
                       "3PM": t["3PM"], "3PA": t["3PA"], "2PM": t["2FGM"], "2PA": t["2FGA"], "FG%": t["FG%"],
                       "FT%": t["FT%"], "3P%": t["3P%"], "2P%": t["2FG%"], "STPG": t["SPG"], "BLKPG": t["BPG"],
                       "PF": t["PF"]}
                for k, mine in chk.items():
                    if k in d and abs(num(d[k]) - mine) > 0.11:
                        if t.get("GamesWithoutBoxScore") and k in ("PPG", "STPG", "BLKPG"):
                            # the site divides by a games count that includes a game whose box score is empty; we do not
                            log(f"  info (explained) {r[0]}: {k} site={d[k]} ours={mine}  [{t['GamesWithoutBoxScore']} game(s) "
                                f"without box score are left out of GP here]")
                            continue
                        log(f"  {r[0]}: {k} site={d[k]} ours={mine}"); bad += 1
        pl = {r["person_id"]: r for r in stats if r["record_type"] == "player" and r.get("person_id")}
        seen = 0
        for heads, rows, raw in player_rows(get(f"{BASE}/en/competition/{cid}/statistics/player")):
            d = dict(zip(heads, rows))
            pid = raw
            p = pl.get(pid)
            if not p:
                log(f"  player page has '{d.get('Player')}' (person {pid}) which we do not have"); bad += 1
                continue
            seen += 1
            chk = (("MPG", p["MPG"]), ("RPG", p["RPG"]), ("PPG", p["PPG"]), ("APG", p["APG"]), ("FG%", p["FG%"]),
                   ("FT%", p["FT%"]), ("3P%", p["3P%"]), ("PTS", p["Pts"]), ("AST", p["Ast"]), ("STL", p["Stl"]),
                   ("BLK", p["Blk"]))
            for k, mine in chk:
                if k in d and abs(num(d[k]) - mine) > 0.11:
                    log(f"  {d.get('Player')}: {k} site={d[k]} ours={mine}"); bad += 1
        log(f"  players matched by person id: {seen} of {len(pl)} on our side")
    except Exception as e:
        log(f"  verify failed: {e}")
        return
    log("  verify: OK - no differences" if not bad else f"  verify: {bad} difference(s) listed above")


if __name__ == "__main__":
    main()
