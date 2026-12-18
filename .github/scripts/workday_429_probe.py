"""One-off diagnostic: what makes Workday answer 429?

Sends ONE list request (offset 0, the cheapest call the fetcher makes) to each
of N tenants on one data center, in several phases that each change one thing:

  A  production headers (User-Agent: Bruce/1.0), 0.5s between requests
  B  browser-like headers,                        0.5s
  C  production headers,                          3s
  D  browser-like headers,                        3s
  A2 production headers again, 0.5s (control: did the limit decay?)

with a cooldown between phases. No retries, so every 429 is counted as-is.

This repo is PUBLIC: output is aggregate counts, status codes, response header
names and rate-limit-related header values only. Never tenant names or URLs.

Usage: python3 workday_429_probe.py <companies file> <data center, e.g. wd5>
"""

from __future__ import annotations

import collections
import json
import random
import re
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

SAMPLE = 40
COOLDOWN_SECONDS = 120
TIMEOUT = 20

PROD_HEADERS = {"User-Agent": "Bruce/1.0", "Content-Type": "application/json"}
BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Content-Type": "application/json",
    "Accept": "application/json",
    "Accept-Language": "en-US,en;q=0.9",
}

PHASES = [
    ("A  prod UA, 0.5s", PROD_HEADERS, 0.5),
    ("B  browser, 0.5s", BROWSER_HEADERS, 0.5),
    ("C  prod UA, 3s", PROD_HEADERS, 3.0),
    ("D  browser, 3s", BROWSER_HEADERS, 3.0),
    ("A2 prod UA, 0.5s (control)", PROD_HEADERS, 0.5),
]

# Header values worth printing: anything rate-limit or edge related. Other
# headers are listed by name only.
LOCALE = re.compile(r"^[a-z]{2,3}-[A-Z]{2}$")  # same rule as the Workday adapter
INTERESTING = ("retry-after", "ratelimit", "rate-limit", "server", "via", "x-cache", "cf-", "akamai", "x-envoy")


def targets(path: str, dc: str) -> list[tuple[str, str]]:
    out = []
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line.startswith("https://") or f".{dc}.myworkdayjobs.com" not in line:
            continue
        parsed = urlparse(line.rstrip("/"))
        host = parsed.hostname or ""
        segments = [s for s in parsed.path.strip("/").split("/") if s]
        if segments and LOCALE.match(segments[0]):
            segments = segments[1:]
        out.append((host, f"https://{host}/wday/cxs/{host.split('.')[0]}/{'/'.join(segments)}/jobs"))
    return out


def one(url: str, headers: dict) -> tuple[int | str, float, dict, str]:
    body = json.dumps({"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": ""}).encode()
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    start = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            resp.read()
            return resp.status, time.monotonic() - start, dict(resp.headers), ""
    except urllib.error.HTTPError as exc:
        snippet = exc.read(300).decode("utf-8", "replace").replace("\n", " ")
        return exc.code, time.monotonic() - start, dict(exc.headers or {}), snippet
    except Exception as exc:  # noqa: BLE001 -- diagnostic: record and move on
        return type(exc).__name__, time.monotonic() - start, {}, ""


def run_phase(name: str, sample: list[tuple[str, str]], headers: dict, gap: float) -> None:
    statuses: collections.Counter = collections.Counter()
    first_429 = None
    retry_after = collections.Counter()
    header_names: collections.Counter = collections.Counter()
    values: collections.Counter = collections.Counter()
    snippets: collections.Counter = collections.Counter()
    latencies = []
    started = time.monotonic()
    for i, (_host, url) in enumerate(sample):
        status, latency, hdrs, snippet = one(url, headers)
        statuses[status] += 1
        latencies.append(latency)
        if status == 429:
            if first_429 is None:
                first_429 = i + 1
            lower = {k.lower(): v for k, v in hdrs.items()}
            retry_after[lower.get("retry-after", "(none)")] += 1
            header_names.update(lower)
            for k, v in lower.items():
                if any(t in k for t in INTERESTING):
                    values[f"{k}: {v[:80]}"] += 1
            snippets[snippet[:150]] += 1
        time.sleep(gap)
    n = len(sample)
    print(f"\n=== {name}: {n} requests in {time.monotonic() - started:.0f}s")
    print(f"  status: {dict(statuses)}  ->  429 rate {statuses[429] / n:.0%}")
    print(f"  first 429 at request #{first_429}" if first_429 else "  no 429s")
    lat = sorted(latencies)
    print(f"  latency median {lat[n // 2]:.2f}s, max {lat[-1]:.2f}s")
    if statuses[429]:
        print(f"  Retry-After values: {dict(retry_after)}")
        print(f"  429 header names: {sorted(header_names)}")
        for v, c in values.most_common(12):
            print(f"    {c:>3}x {v}")
        for s, c in snippets.most_common(3):
            print(f"  429 body ({c}x): {s!r}")


def main() -> int:
    path, dc = sys.argv[1], sys.argv[2]
    pool = targets(path, dc)
    random.seed(dc)
    sample = random.sample(pool, min(SAMPLE, len(pool)))
    print(f"{dc}: {len(pool)} tenants listed, probing a fixed random sample of {len(sample)}")
    for i, (name, headers, gap) in enumerate(PHASES):
        if i:
            time.sleep(COOLDOWN_SECONDS)
        run_phase(name, sample, headers, gap)
    return 0


if __name__ == "__main__":
    sys.exit(main())
