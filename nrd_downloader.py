#!/usr/bin/env python3
"""NRD downloader: keep a rolling blocklist of newly registered domains.

Downloads the daily newly registered domains files from the DomainKits API,
keeps the last N days, and writes them in the format your DNS blocker reads
(Pi-hole, AdGuard Home, hosts, dnsmasq, Unbound or plain).

Python 3.8+, standard library only.

    python3 nrd_downloader.py dk_xxx 3 pihole
"""

import argparse
import datetime as dt
import gzip
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

__version__ = "1.1.0"

API_URL = os.environ.get(
    "NRD_API_URL", "https://premium-api.domainkits.com/api/v1/nrds/download"
)
USER_AGENT = "nrd-downloader/" + __version__
DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}$")

FORMATS = {
    # name: (comment prefix, line template)
    "pihole": ("#", "{d}"),
    "plain": ("#", "{d}"),
    "adguard": ("!", "||{d}^"),
    "hosts": ("#", "0.0.0.0 {d}"),
    "dnsmasq": ("#", "address=/{d}/#"),
    "unbound": ("#", 'local-zone: "{d}." always_nxdomain'),
}
FORMAT_ALIASES = {"pi-hole": "pihole", "adguardhome": "adguard", "adguard-home": "adguard",
                  "domains": "plain", "txt": "plain"}


class ApiError(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def log(msg):
    print("[nrd-downloader] " + msg, file=sys.stderr)


def fetch_day(key, day, tld, dest):
    """Download one daily file to dest. Returns True, or False if it does not exist."""
    query = {"type": "domains_only", "date": day.isoformat()}
    if tld:
        query["tld"] = tld
    req = urllib.request.Request(
        API_URL + "?" + urllib.parse.urlencode(query),
        headers={"Authorization": "Bearer " + key, "User-Agent": USER_AGENT},
    )
    opener = urllib.request.build_opener(NoRedirect)
    try:
        resp = opener.open(req, timeout=60)
        location = None
        body = resp.read()
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308):
            location = e.headers.get("Location")
            body = b""
        elif e.code == 404:
            return False
        else:
            detail = e.read().decode("utf-8", "replace")[:300]
            if e.code == 401:
                raise ApiError("API key rejected (401). Check --key. " + detail)
            if e.code == 403:
                raise ApiError("date outside your plan (403): " + day.isoformat())
            raise ApiError("HTTP %d for %s: %s" % (e.code, day.isoformat(), detail))
    if location is None:
        if body[:2] == b"\x1f\x8b":
            data = body
        else:
            raise ApiError("unexpected response for %s: %s" % (day.isoformat(), body[:200]))
    else:
        # The signed URL needs no API key: do not send it to the file host.
        file_req = urllib.request.Request(location, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(file_req, timeout=300) as r:
            data = r.read()
    if data[:2] != b"\x1f\x8b":
        raise ApiError("downloaded file for %s is not gzip" % day.isoformat())
    tmp = dest + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, dest)
    return True


def cache_name(cache_dir, tld, day):
    return os.path.join(cache_dir, "nrd-%s-%s.txt.gz" % (tld or "all", day.isoformat()))


def update_cache(key, days, tld, cache_dir, today):
    """Make sure the newest `days` daily files are in cache_dir. Returns their paths, newest first."""
    os.makedirs(cache_dir, exist_ok=True)
    found = []
    # The newest file is usually today or yesterday (UTC); look back a little further for gaps.
    for back in range(days + 3):
        if len(found) == days:
            break
        day = today - dt.timedelta(days=back)
        path = cache_name(cache_dir, tld, day)
        if os.path.exists(path):
            found.append(path)
            continue
        try:
            if fetch_day(key, day, tld, path):
                log("downloaded %s" % day.isoformat())
                found.append(path)
        except ApiError as e:
            if "outside your plan" in str(e):
                log(str(e) + "; stopping here")
                break
            raise
    # Rolling: drop cached files that are no longer in the window.
    keep = set(found)
    prefix = "nrd-%s-" % (tld or "all")
    for name in os.listdir(cache_dir):
        path = os.path.join(cache_dir, name)
        if name.startswith(prefix) and name.endswith(".txt.gz") and path not in keep:
            os.remove(path)
            log("removed old file " + name)
    return found


def write_list(files, fmt, output, days, tld):
    prefix, template = FORMATS[fmt]
    out_dir = os.path.dirname(os.path.abspath(output))
    os.makedirs(out_dir, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".nrd-", dir=out_dir)
    count = 0
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
        out.write("%s Title: Newly registered domains, last %d days (%s)\n" % (prefix, days, tld or "all TLDs"))
        out.write("%s Source: DomainKits API, https://domainkits.com\n" % prefix)
        out.write("%s Generated by nrd-downloader %s at %s\n" % (prefix, __version__, now))
        out.write("%s Files: %s\n" % (prefix, ", ".join(os.path.basename(f) for f in files)))
        written = set() if fmt == "unbound" else None  # Unbound warns on duplicate zones
        for path in files:
            seen = set()  # dedupe within one day; days rarely overlap and blockers dedupe anyway
            with gzip.open(path, "rt", encoding="utf-8", errors="replace") as f:
                for line in f:
                    d = line.strip().lower().rstrip(".")
                    if not d or d in seen or not DOMAIN_RE.match(d):
                        continue
                    seen.add(d)
                    if written is not None:
                        if d in written:
                            continue
                        written.add(d)
                    out.write(template.format(d=d) + "\n")
                    count += 1
    os.chmod(tmp, 0o644)
    os.replace(tmp, output)
    return count


def main(argv=None):
    p = argparse.ArgumentParser(
        description="Rolling blocklist of newly registered domains from the DomainKits API.")
    p.add_argument("args", nargs="*", metavar="KEY DAYS TOOL",
                   help="API key, days, tool, e.g.: dk_xxx 3 pihole")
    p.add_argument("--key", default=os.environ.get("DOMAINKITS_API_KEY"),
                   help="DomainKits API key (or set DOMAINKITS_API_KEY)")
    p.add_argument("--days", type=int, default=3, help="days to keep (default 3; your plan sets the maximum)")
    p.add_argument("--format", default="pihole",
                   help="pihole, adguard, hosts, dnsmasq, unbound or plain (default pihole)")
    p.add_argument("--output", default=None, help="output file (default ./nrd-<format>.txt)")
    p.add_argument("--cache-dir", default=None, help="where daily files are kept (default ./nrd-cache)")
    p.add_argument("--tld", default=None, help="one TLD only, e.g. com (default all TLDs)")
    p.add_argument("--version", action="version", version=__version__)
    a = p.parse_args(argv)
    if len(a.args) == 3:
        a.key, a.days, a.format = a.args
    elif len(a.args) == 2:
        a.days, a.format = a.args
    elif a.args:
        p.error("expected: KEY DAYS TOOL, e.g. dk_xxx 3 pihole")
    try:
        a.days = int(a.days)
    except ValueError:
        p.error("days must be a number")

    fmt = FORMAT_ALIASES.get(a.format.lower(), a.format.lower())
    if fmt not in FORMATS:
        p.error("unknown format %r; use one of: %s" % (a.format, ", ".join(sorted(FORMATS))))
    if not a.key:
        p.error("no API key: pass --key or set DOMAINKITS_API_KEY (free key at https://domainkits.com)")
    if not 1 <= a.days <= 90:
        p.error("--days must be between 1 and 90")
    tld = a.tld.lower().lstrip(".") if a.tld else None
    output = a.output or "nrd-%s.txt" % fmt
    cache_dir = a.cache_dir or "nrd-cache"

    today = dt.datetime.now(dt.timezone.utc).date()
    for attempt in range(3):
        try:
            files = update_cache(a.key, a.days, tld, cache_dir, today)
            break
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if attempt == 2:
                log("network error: %s" % e)
                return 1
            time.sleep(10 * (attempt + 1))
        except ApiError as e:
            log(str(e))
            return 1
    if not files:
        log("no daily files available; output not changed")
        return 1
    count = write_list(files, fmt, output, a.days, tld)
    log("wrote %d domains from %d day(s) to %s" % (count, len(files), output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
