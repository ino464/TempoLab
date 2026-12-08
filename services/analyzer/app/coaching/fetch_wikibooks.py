"""Downloads the Wikibooks "Chess" book so the ingest script can use it.

Run from services/analyzer (needs internet):
    uv run python -m app.coaching.fetch_wikibooks

Saves each page's HTML to data/raw/wikibooks-chess/. The text is CC BY-SA 4.0:
credit Wikibooks and share changes under the same license.
"""

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

API = "https://en.wikibooks.org/w/api.php"
OUT_DIR = Path(__file__).resolve().parents[2] / "data" / "raw" / "wikibooks-chess"
USER_AGENT = "TempoLab/0.1 (chess coaching passage import)"

Fetch = Callable[[dict[str, str]], dict]


def api_get(params: dict[str, str], attempts: int = 6) -> dict:
    """GET the MediaWiki API, backing off when the server says to slow down."""
    query = urllib.parse.urlencode({**params, "format": "json", "formatversion": "2"})
    request = urllib.request.Request(
        f"{API}?{query}", headers={"User-Agent": USER_AGENT}
    )
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code not in (429, 503) or attempt == attempts - 1:
                raise
            retry_after = error.headers.get("Retry-After", "")
            wait = int(retry_after) if retry_after.isdigit() else 2 ** (attempt + 1)
            print(f"  rate limited, waiting {wait}s")
            time.sleep(wait)
    raise RuntimeError("unreachable")


def list_pages(fetch: Fetch = api_get, prefix: str = "Chess") -> list[str]:
    """The book's main page plus every subpage ("Chess/...")."""
    titles = [prefix]
    params = {
        "action": "query",
        "list": "allpages",
        "apprefix": f"{prefix}/",
        "apnamespace": "0",
        "apfilterredir": "nonredirects",
        "aplimit": "max",
    }
    while True:
        data = fetch(params)
        titles += [page["title"] for page in data["query"]["allpages"]]
        if "continue" not in data:
            return titles
        params = {**params, **data["continue"]}


def slug(title: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", title).strip("_")


def main(fetch: Fetch = api_get, out_dir: Path = OUT_DIR, delay_s: float = 1.0):
    """Download every page. Safe to re-run: pages already saved are skipped."""
    out_dir.mkdir(parents=True, exist_ok=True)
    titles = list_pages(fetch)
    for number, title in enumerate(titles, start=1):
        path = out_dir / f"{slug(title)}.html"
        if path.exists():
            continue
        data = fetch({"action": "parse", "page": title, "prop": "text"})
        if "parse" in data:
            path.write_text(data["parse"]["text"], encoding="utf-8")
        print(f"[{number}/{len(titles)}] {title}")
        time.sleep(delay_s)


if __name__ == "__main__":
    main()
