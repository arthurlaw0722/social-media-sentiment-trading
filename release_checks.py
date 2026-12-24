"""Independent Pages deployment checks: no provider credentials or plaintext."""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import time
from urllib.parse import quote, urljoin, urlsplit
from urllib.request import Request, urlopen

ASSETS = ("BTC", "ETH", "SOL", "BNB", "XRP", "NVDA", "TSLA", "AAPL", "MSFT", "AMD")
FILES = ("index.html", "research.html", *(f"data/pulse_{kind}_{asset}.json"
          for kind in ("telemetry", "live") for asset in ASSETS))
SEALED_FIELDS = {"schema_version", "kind", "encoding", "nonce", "ciphertext"}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def validate_site_source(site):
    if site.get("build_type") != "workflow":
        raise ValueError("Pages Source must be GitHub Actions, not Deploy from a branch")


def check_source():
    repo = os.environ["GITHUB_REPOSITORY"]
    if len(repo.split("/")) != 2:
        raise ValueError("Invalid repository")
    req = Request(f"https://api.github.com/repos/{quote(repo,safe='/')}/pages",
                  headers={"Accept": "application/vnd.github+json",
                           "Authorization": "Bearer " + os.environ["GH_TOKEN"],
                           "X-GitHub-Api-Version": "2022-11-28"})
    with urlopen(req, timeout=20) as r:
        validate_site_source(json.load(r))
    print("Verified Pages uses GitHub Actions")


def validate_snapshot(path, raw):
    if not path.endswith(".json"):
        return
    payload = json.loads(raw)
    asset = path.rsplit("_", 1)[-1].removesuffix(".json")
    if path.startswith("data/pulse_live_"):
        if (set(payload) != SEALED_FIELDS or payload["schema_version"] != "pulse.live.sealed.v1"
                or payload["kind"] != asset or payload["encoding"] != "gzip"
                or not payload["nonce"] or not payload["ciphertext"]):
            raise ValueError(f"Invalid encrypted envelope: {asset}")
    elif payload.get("schema_version") != "pulse.telemetry.open.v1" or payload.get("asset") != asset:
        raise ValueError(f"Invalid public telemetry: {asset}")


def manifest(root):
    result = {}
    for file in FILES:
        raw = (root / file).read_bytes()
        validate_snapshot(file, raw)
        result[file] = digest(raw)
    # Include hashed frontend entry assets, so a mismatched HTML/JS release cannot pass.
    assets = sorted(p for p in (root / "dashboard-assets").glob("*") if p.suffix in (".js", ".css"))
    if not assets:
        raise ValueError("Missing built dashboard")
    for p in assets:
        result[p.relative_to(root).as_posix()] = digest(p.read_bytes())
    return result


def verify(site, expected, *, attempts=8, delay=15):
    if urlsplit(site).scheme != "https" or not set(FILES) <= set(expected):
        raise ValueError("Invalid Pages URL or release manifest")
    if any(not (p in FILES or p.startswith("dashboard-assets/")) or ".." in p.split("/")
           for p in expected):
        raise ValueError("Unexpected release file")
    base = site.rstrip("/") + "/"
    def check(item):
        path, sha = item
        try:
            req = Request(urljoin(base, path) + "?release=" + sha[:16], headers={"Cache-Control":"no-cache"})
            with urlopen(req, timeout=15) as r:
                raw = r.read(8_000_000)
            validate_snapshot(path, raw)
            return path if digest(raw) != sha else None
        except Exception:
            return path
    remaining = list(expected.items())
    for _ in range(attempts):
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            failures = [p for p in pool.map(check, remaining) if p]
        if not failures:
            print(f"Verified {len(expected)} deployed files, 10 public + 10 sealed, exact SHA-256 matches")
            return
        remaining = [(p, expected[p]) for p in failures]
        time.sleep(delay)
    raise RuntimeError("Deployed release missing or mismatched: " + ", ".join(p for p,_ in remaining))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=("check-source","manifest","verify"))
    p.add_argument("--root", type=Path, default=Path("docs"))
    a = p.parse_args()
    if a.command == "check-source":
        check_source()
    elif a.command == "manifest":
        value = json.dumps(manifest(a.root), separators=(",",":"))
        with open(os.environ["GITHUB_OUTPUT"],"a") as f:
            f.write("manifest="+value+"\n")
    else:
        verify(os.environ["PAGES_URL"], json.loads(os.environ["RELEASE_MANIFEST"]))


if __name__ == "__main__":
    main()
