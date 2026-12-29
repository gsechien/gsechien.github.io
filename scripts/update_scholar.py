#!/usr/bin/env python3
"""Fetch Google Scholar metrics for one profile and save them to scholar.json.

Runs daily from .github/workflows/update-scholar.yml. Tries SerpApi first when a
SERPAPI_KEY secret is set (reliable), then the public Scholar page directly (Google
often blocks requests from GitHub's servers). If every source fails, scholar.json is
left unchanged, so the website keeps the last good numbers, and the run is marked as
failed so GitHub notifies you.
"""
import datetime
import json
import os
import re
import sys
import urllib.parse
import urllib.request

SCHOLAR_USER = "eeRyk9UAAAAJ"
OUT_FILE = "scholar.json"
PROFILE_URL = f"https://scholar.google.com/citations?user={SCHOLAR_USER}&hl=en"


def from_serpapi(key):
    query = urllib.parse.urlencode({
        "engine": "google_scholar_author", "author_id": SCHOLAR_USER, "hl": "en", "api_key": key,
    })
    with urllib.request.urlopen(f"https://serpapi.com/search.json?{query}", timeout=60) as resp:
        data = json.load(resp)
    if "error" in data:
        raise RuntimeError(f"SerpApi error: {data['error']}")
    metrics = {}
    for row in data["cited_by"]["table"]:          # [{"citations": {...}}, {"h_index": {...}}, {"i10_index": {...}}]
        for name, values in row.items():
            since_key = next(k for k in values if k.startswith("since_"))
            metrics[name] = {"all": int(values["all"]), "since": int(values[since_key]),
                             "since_year": int(since_key.split("_")[1])}
    return metrics


def from_scholar_page():
    req = urllib.request.Request(PROFILE_URL, headers={
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    })
    with urllib.request.urlopen(req, timeout=60) as resp:
        html = resp.read().decode("utf-8", "replace")
    return parse_scholar_html(html)


def parse_scholar_html(html):
    cells = [int(n) for n in re.findall(r'<td class="gsc_rsb_std">(\d+)</td>', html)]
    if len(cells) < 6:
        raise RuntimeError("Citation table not found; Google may have blocked the request.")
    since = re.search(r'<th class="gsc_rsb_sth">Since (\d{4})</th>', html)
    year = int(since.group(1)) if since else None
    names = ["citations", "h_index", "i10_index"]
    return {name: {"all": cells[2 * i], "since": cells[2 * i + 1], "since_year": year}
            for i, name in enumerate(names)}


def main():
    key = os.environ.get("SERPAPI_KEY", "").strip()
    sources = ([("SerpApi", lambda: from_serpapi(key))] if key else []) + [("Scholar page", from_scholar_page)]
    if not key:
        print("::warning::No SERPAPI_KEY secret found; trying the Scholar page directly, which Google often blocks.")
    metrics, errors = None, []
    for label, fetch in sources:
        try:
            metrics = fetch()
            if all(name in metrics for name in ("citations", "h_index", "i10_index")):
                print(f"Fetched metrics via {label}.")
                break
            errors.append(f"{label}: incomplete response")
            metrics = None
        except Exception as err:
            errors.append(f"{label}: {err}")
    if metrics is None:  # keep the last good file and fail the run so GitHub sends a notification
        print(f"::error::Could not update Google Scholar metrics ({'; '.join(errors)}). {OUT_FILE} left unchanged.")
        return 1
    record = {"source": "Google Scholar", "profile": PROFILE_URL,
              "updated": datetime.date.today().isoformat(), **metrics}
    with open(OUT_FILE, "w") as f:
        json.dump(record, f, indent=2)
        f.write("\n")
    c, h, i = (metrics[k]["all"] for k in ("citations", "h_index", "i10_index"))
    print(f"Updated {OUT_FILE}: {c} citations, h-index {h}, i10-index {i}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
