"""Team-name aliases for the PUBLISHED NCAA output (see team_name_aliases.json and README.md).

    from ncaa_aliases import alias
    alias("University of the South")  ->  "University of the South (Sewanee)"

Rules (so the scraper / team lists cannot break):
  * exact match on the name NCAA sends; anything else is returned unchanged
  * idempotent: an already-aliased name is returned unchanged
  * if team_name_aliases.json is missing or invalid we print a warning and publish the original names
    (the pipeline never fails because of the alias file)
  * ONLY the final output files use it - scraping and the "did this team play" matching keep the NCAA name
"""
import json
import os

_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "team_name_aliases.json")
_MAP = None


def _load():
    global _MAP
    if _MAP is None:
        _MAP = {}
        try:
            with open(_PATH, "r", encoding="utf-8") as f:
                raw = json.load(f)
            _MAP = {k: v for k, v in raw.items()
                    if not k.startswith("_") and isinstance(k, str) and isinstance(v, str) and v.strip()}
        except FileNotFoundError:
            print(f"[ALIAS] WARN {_PATH} not found - publishing original team names")
        except Exception as e:
            print(f"[ALIAS] WARN could not read {_PATH}: {e} - publishing original team names")
    return _MAP


def alias(name):
    if not isinstance(name, str):
        return name
    return _load().get(name, name)
