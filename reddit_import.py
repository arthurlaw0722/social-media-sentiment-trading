"""Optional, explicit read-only collection with a user-supplied approved OAuth token."""
import argparse
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


class ImportErrorSafe(ValueError):
    pass


class NoRedirect(HTTPRedirectHandler):
    # A bearer token must never be forwarded to a different origin.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def collect(subreddit, ticker, limit, token, agent):
    if not re.fullmatch(r"[A-Za-z0-9_]{2,21}", subreddit or ""):
        raise ImportErrorSafe("Use the subreddit name without r/ or a URL.")
    if not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,9}", ticker or ""):
        raise ImportErrorSafe("Use one uppercase ticker such as NVDA.")
    if not 1 <= limit <= 100 or not token or not agent:
        raise ImportErrorSafe("Set an approved OAuth token and descriptive User-Agent. Limit must be 1–100.")
    url = "https://oauth.reddit.com/r/" + subreddit + "/new?" + urlencode({"limit": limit, "raw_json": 1})
    try:
        req = Request(url, headers={"Authorization": "Bearer " + token, "User-Agent": agent, "Accept": "application/json"})
        with build_opener(NoRedirect()).open(req, timeout=15) as response:
            body = response.read(2 * 1024 * 1024 + 1)
        if len(body) > 2 * 1024 * 1024:
            raise ImportErrorSafe("Reddit response exceeded the safety cap. Reduce --limit.")
        listing = json.loads(body)["data"]["children"]
        if not isinstance(listing, list):
            raise TypeError
    except HTTPError as e:
        advice = "Confirm OAuth and approved access." if e.code in (401, 403) else (
            "Rate limited; wait before retrying." if e.code == 429 else "No data was saved.")
        raise ImportErrorSafe(f"Reddit returned HTTP {e.code}. {advice}") from None
    except (URLError, TimeoutError, KeyError, TypeError, UnicodeError, json.JSONDecodeError, ValueError) as e:
        if isinstance(e, ImportErrorSafe):
            raise
        raise ImportErrorSafe("Reddit did not return a readable listing. No data was saved.") from None
    pattern = re.compile(r"(?<![A-Za-z0-9.])\$?" + re.escape(ticker) + r"(?![A-Za-z0-9.])")
    rows = []
    for item in listing[:limit]:
        try:
            post = item["data"]
            body = post.get("selftext") or ""
            if body in ("[removed]", "[deleted]") or post.get("over_18") or post.get("removed_by_category"):
                continue
            text = (str(post.get("title") or "") + " " + str(body)).strip()
            if not pattern.search(text):
                continue
            when = datetime.fromtimestamp(float(post["created_utc"]), timezone.utc)
            rows.append({"timestamp": when.isoformat(), "text": text[:4000]})
        except (KeyError, AttributeError, TypeError, ValueError, OSError, OverflowError):
            continue
    return rows


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--subreddit", default="wallstreetbets")
    cli.add_argument("--ticker", required=True)
    cli.add_argument("--limit", type=int, default=50)
    cli.add_argument("--output", type=Path, default=Path("exports/reddit_posts.csv"))
    args = cli.parse_args()
    try:
        rows = collect(args.subreddit, args.ticker, args.limit,
                       os.environ.get("REDDIT_ACCESS_TOKEN"), os.environ.get("REDDIT_USER_AGENT"))
        if not rows:
            raise ImportErrorSafe("No matching posts in that listing. No CSV was created.")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=["timestamp", "text"])
            writer.writeheader()
            writer.writerows(rows)
    except (ImportErrorSafe, OSError) as e:
        cli.exit(1, f"{e}\n")
    print(f"Saved {len(rows)} rows locally. Do not commit or redistribute raw post text.")


if __name__ == "__main__":
    main()
