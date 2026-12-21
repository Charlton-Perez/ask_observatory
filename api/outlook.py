"""GET /api/outlook?token=…  →  front-page "records to watch" outlook (JSON).
GET /api/outlook          →  the same, for the public card page (/outlook), unless
                             OUTLOOK_PUBLIC=0.

Fetches the Met Office Site-Specific Blended Probabilistic forecast (one request)
for the observatory, maps it onto observatory days and compares it with
data/records.json (built by scripts/build_stats.py). The Met Office data is never stored: under the
Weather DataHub terms it may only reach users through this application. The
response contains only our derived outlook (medians and 10th–90th percentiles
for 7 days, with attribution), not the raw feed.

The CDN caches responses (keyed on the full URL, including the token) for
CACHE_SECONDS, and failures for ERROR_CACHE_SECONDS, so even a persistent
error uses at most ~24 calls a day per URL per CDN region, inside the free
plan's 55. Any other query string is refused before calling the Met Office, so
random parameters can't bypass the cache and use up the daily allowance.

Env: METOFFICE_BLENDED_API_KEY (or METOFFICE_API_KEY), INVITE_TOKEN,
OUTLOOK_PUBLIC (default on; "0" requires the token), and optionally
OBSERVATORY_LAT / _LON.
"""

import json
import os
import sys
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ruao.forecast import fetch, observatory_days  # noqa: E402
from ruao.outlook import ATTRIBUTION, DISCLAIMER, build_outlook  # noqa: E402

CACHE_SECONDS = 3 * 3600
ERROR_CACHE_SECONDS = 3600


def make_outlook():
    key = (os.environ.get("METOFFICE_BLENDED_API_KEY") or os.environ.get("METOFFICE_API_KEY") or "").strip().strip("\"'")
    if not key:
        return {"status": "unavailable", "reason": "not_configured"}, ERROR_CACHE_SECONDS
    records = json.loads((ROOT / "data" / "records.json").read_text())
    try:
        forecast = observatory_days(fetch(key))
    except Exception as e:  # network / API errors: show a quiet "unavailable" card
        print(f"Met Office fetch failed: {e!r}", file=sys.stderr)
        return {"status": "unavailable", "reason": "fetch_failed",
                "attribution": ATTRIBUTION, "disclaimer": DISCLAIMER}, ERROR_CACHE_SECONDS
    return build_outlook(forecast, records, datetime.now(timezone.utc)), CACHE_SECONDS


class handler(BaseHTTPRequestHandler):
    def _send(self, status, body, cache_seconds=0):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        if cache_seconds:
            self.send_header("Cache-Control", "max-age=0")
            self.send_header("CDN-Cache-Control", f"max-age={cache_seconds}, stale-while-revalidate={cache_seconds}")
        else:
            self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        query = parse_qs(urlparse(self.path).query, keep_blank_values=True)
        public = os.environ.get("OUTLOOK_PUBLIC", "1") != "0"
        if not query and public:
            pass
        elif set(query) == {"token"} and len(query["token"]) == 1:
            expected = os.environ.get("INVITE_TOKEN")
            if not expected or query["token"][0] != expected:
                return self._send(401, {"status": "unauthorized"})
        elif not query:
            return self._send(401, {"status": "unauthorized"})
        else:
            return self._send(400, {"status": "bad_request"})
        try:
            body, ttl = make_outlook()
        except Exception as e:
            print(f"Outlook failed: {e!r}", file=sys.stderr)
            return self._send(500, {"status": "error"})
        self._send(200, body, ttl)
