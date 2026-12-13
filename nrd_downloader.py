#!/usr/bin/env python3
"""NRD list downloader: a rolling blocklist of newly registered domains.

    sudo python3 nrd_downloader.py dk_xxx 3 pihole

Downloads the daily newly registered domains files from the DomainKits API,
keeps the last N days, and sets the list up in your DNS blocker:

  pihole    finds Pi-hole (installed or in Docker), adds the list, updates gravity
  adguard   finds AdGuard Home (installed, snap or Docker), adds the list
  dnsmasq   writes /etc/dnsmasq.d/nrd-list.conf and restarts dnsmasq
  unbound   writes into OPNsense's or Debian's Unbound config folder and reloads
  hosts     writes a hosts-format file
  plain     writes one domain per line

Run as root, it also saves the settings and installs a daily cron job, so the
list keeps rolling with no further steps. With --output it only writes a file.

Python 3.8+, standard library only.
"""

import argparse
import datetime as dt
import gzip
import json
import os
import random
import re
import shutil
import sqlite3
import subprocess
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
USER_AGENT = "nrd-list-downloader/" + __version__
DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}$")
LIST_NAME = "nrd-list.txt"
LIST_TITLE = "Newly registered domains (nrd-list-downloader)"
CONFIG_PATH = "/etc/nrd-list-downloader.json"
CRON_PATH = "/etc/cron.d/nrd-list-downloader"
SYSTEM_CACHE = "/var/cache/nrd-list-downloader"

FORMATS = {
    # name: (comment prefix, first line after the header, line template)
    "pihole": ("#", None, "{d}"),
    "plain": ("#", None, "{d}"),
    "adguard": ("!", None, "||{d}^"),
    "hosts": ("#", None, "0.0.0.0 {d}"),
    "dnsmasq": ("#", None, "address=/{d}/#"),
    "unbound": ("#", "server:", 'local-zone: "{d}." always_nxdomain'),
}
FORMAT_ALIASES = {"pi-hole": "pihole", "adguardhome": "adguard", "adguard-home": "adguard",
                  "agh": "adguard", "domains": "plain", "txt": "plain", "opnsense": "unbound",
                  "openwrt": "dnsmasq"}


class ApiError(Exception):
    pass


class SetupError(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def log(msg):
    print("[nrd-list-downloader] " + msg, file=sys.stderr, flush=True)


# ---------------------------------------------------------------- download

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
                raise ApiError("API key rejected (401). Check the key. " + detail)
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
    # The newest file is today's once it is published (08:00-10:00 UTC), else yesterday's.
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


def download(key, days, tld, cache_dir):
    today = dt.datetime.now(dt.timezone.utc).date()
    for attempt in range(3):
        try:
            return update_cache(key, days, tld, cache_dir, today)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if attempt == 2:
                raise ApiError("network error: %s" % e)
            time.sleep(10 * (attempt + 1))


def write_list(files, fmt, output, days, tld):
    prefix, first, template = FORMATS[fmt]
    out_dir = os.path.dirname(os.path.abspath(output))
    os.makedirs(out_dir, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".nrd-", dir=out_dir)
    count = 0
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
        out.write("%s Title: Newly registered domains, last %d days (%s)\n" % (prefix, days, tld or "all TLDs"))
        out.write("%s Source: DomainKits API, https://domainkits.com\n" % prefix)
        out.write("%s Generated by nrd-list-downloader %s at %s\n" % (prefix, __version__, now))
        out.write("%s Files: %s\n" % (prefix, ", ".join(os.path.basename(f) for f in files)))
        if first:
            out.write(first + "\n")
        written = set() if fmt == "unbound" else None  # Unbound warns on duplicate zones
        for path in files:
            seen = set()  # dedupe within one day; blockers dedupe across days themselves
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


# ---------------------------------------------------------------- helpers

def run(cmd, check=True):
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    if check and r.returncode != 0:
        raise SetupError("%s failed: %s" % (" ".join(cmd), r.stdout.strip()[-500:]))
    return r


def is_root():
    return hasattr(os, "geteuid") and os.geteuid() == 0


def docker_containers():
    """Running containers as (name, image)."""
    if not shutil.which("docker"):
        return []
    r = run(["docker", "ps", "--format", "{{.Names}}\t{{.Image}}"], check=False)
    if r.returncode != 0:
        return []
    return [tuple(l.split("\t", 1)) for l in r.stdout.splitlines() if "\t" in l]


def find_container(image_part):
    for name, image in docker_containers():
        if image_part in image:
            return name
    return None


def host_path(container, path_in_container):
    """Map a path inside a container to the host path of its mount."""
    r = run(["docker", "inspect", "-f", "{{json .Mounts}}", container])
    best = None
    for m in json.loads(r.stdout or "[]"):
        dest = m.get("Destination", "").rstrip("/")
        if path_in_container == dest or path_in_container.startswith(dest + "/"):
            if best is None or len(dest) > len(best[0]):
                best = (dest, m.get("Source"))
    if not best:
        return None
    return best[1] + path_in_container[len(best[0]):]


def restart_service(names):
    for name in names:
        if shutil.which("systemctl"):
            if run(["systemctl", "restart", name], check=False).returncode == 0:
                return True
        script = "/etc/init.d/" + name
        if os.path.exists(script) and run([script, "restart"], check=False).returncode == 0:
            return True
    return False


# ---------------------------------------------------------------- Pi-hole

PIHOLE_DB = "/etc/pihole/gravity.db"
PIHOLE_LIST = "/etc/pihole/" + LIST_NAME
PIHOLE_SQL = ("INSERT OR IGNORE INTO adlist (address, enabled, comment) "
              "VALUES ('file://%s', 1, '%s');" % (PIHOLE_LIST, LIST_TITLE))


def setup_pihole(files, cfg, first_run):
    if shutil.which("pihole") and os.path.exists(PIHOLE_DB):
        n = write_list(files, "pihole", PIHOLE_LIST, cfg["days"], cfg["tld"])
        con = sqlite3.connect(PIHOLE_DB)
        try:
            added = con.execute(PIHOLE_SQL).rowcount
            con.commit()
        finally:
            con.close()
        if added:
            log("added file://%s to Pi-hole's lists" % PIHOLE_LIST)
        run(["pihole", "-g"])
        return "Pi-hole: %d domains, gravity updated" % n
    c = find_container("pihole")
    if c:
        src = host_path(c, PIHOLE_LIST)
        if not src:
            raise SetupError("Pi-hole container %r has no /etc/pihole mount; mount it to a host folder" % c)
        n = write_list(files, "pihole", src, cfg["days"], cfg["tld"])
        r = run(["docker", "exec", c, "pihole-FTL", "sqlite3", PIHOLE_DB, PIHOLE_SQL + " SELECT changes();"])
        if r.stdout.strip().endswith("1"):
            log("added file://%s to Pi-hole's lists (container %s)" % (PIHOLE_LIST, c))
        run(["docker", "exec", c, "pihole", "-g"])
        return "Pi-hole (Docker %s): %d domains, gravity updated" % (c, n)
    raise SetupError("Pi-hole not found on this machine (no pihole command, no pihole container)")


# ---------------------------------------------------------------- AdGuard Home

AGH_NATIVE = [
    ("/opt/AdGuardHome/AdGuardHome.yaml", "native"),
    ("/var/snap/adguard-home/current/AdGuardHome.yaml", "snap"),
]


def agh_userfilters(yaml_text, default):
    m = re.search(r"^\s*safe_fs_patterns:\s*\n((?:\s+-\s+.*\n)+)", yaml_text, re.M)
    if m:
        for item in re.findall(r"-\s+(\S+)", m.group(1)):
            item = item.strip("'\"")
            if item.endswith("/*"):
                return item[:-2]
    return default


def agh_add_filter(yaml_path, list_path):
    """Add list_path to the filters in AdGuardHome.yaml. Returns True if it was added."""
    with open(yaml_path, encoding="utf-8") as f:
        text = f.read()
    if list_path in text:
        return False
    entry = ("  - enabled: true\n    url: %s\n    name: %s\n    id: %d\n"
             % (list_path, LIST_TITLE, int(time.time())))
    if re.search(r"^filters:\s*\[\]\s*$", text, re.M):
        text = re.sub(r"^filters:\s*\[\]\s*$", "filters:\n" + entry.rstrip("\n"), text, count=1, flags=re.M)
    elif re.search(r"^filters:\s*$", text, re.M):
        text = re.sub(r"^filters:\s*\n", lambda m: m.group(0) + entry, text, count=1, flags=re.M)
    else:
        raise SetupError("no filters section in " + yaml_path)
    with open(yaml_path + ".nrd-tmp", "w", encoding="utf-8") as f:
        f.write(text)
    shutil.copymode(yaml_path, yaml_path + ".nrd-tmp")
    os.replace(yaml_path + ".nrd-tmp", yaml_path)
    return True


def agh_filter_id(yaml_text, list_path):
    m = re.search(r"url:\s*%s\s*\n(?:\s+\w+:.*\n)*?\s+id:\s*(\d+)" % re.escape(list_path), yaml_text)
    return m.group(1) if m else None


def agh_apply(files, cfg, yaml_host, list_path, list_host, cache_host_dir, stop, start, where):
    """Write the list, add it to AdGuardHome.yaml if needed, and make AdGuard Home load it.

    AdGuard Home keeps its own copy of every list in data/filters/<id>.txt and does not
    re-read a local file on restart, so the copy is removed while it is stopped.
    """
    n = write_list(files, "adguard", list_host, cfg["days"], cfg["tld"])
    stop()
    try:
        added = agh_add_filter(yaml_host, list_path)
        with open(yaml_host, encoding="utf-8") as f:
            fid = agh_filter_id(f.read(), list_path)
        if fid and cache_host_dir:
            cached = os.path.join(cache_host_dir, fid + ".txt")
            if os.path.exists(cached):
                os.remove(cached)
    finally:
        start()
    if added:
        log("added %s to AdGuard Home's blocklists" % list_path)
    return "AdGuard Home%s: %d rules in %s, reloaded" % (where, n, list_path)


def setup_adguard(files, cfg, first_run):
    for yaml_path, kind in AGH_NATIVE:
        if os.path.exists(yaml_path):
            base = os.path.dirname(yaml_path)
            with open(yaml_path, encoding="utf-8") as f:
                folder = agh_userfilters(f.read(), os.path.join(base, "userfilters"))
            list_path = os.path.join(folder, LIST_NAME)
            if kind == "snap":
                stop = lambda: run(["snap", "stop", "adguard-home"], check=False)
                start = lambda: run(["snap", "start", "adguard-home"], check=False)
            else:
                binary = os.path.join(base, "AdGuardHome")
                stop = lambda: run([binary, "-s", "stop"], check=False)
                start = lambda: run([binary, "-s", "start"], check=False)
            return agh_apply(files, cfg, yaml_path, list_path, list_path,
                             os.path.join(base, "data", "filters"), stop, start, "")
    c = find_container("adguardhome")
    if c:
        yaml_host = host_path(c, "/opt/adguardhome/conf/AdGuardHome.yaml")
        if not yaml_host or not os.path.exists(yaml_host):
            raise SetupError("AdGuard Home container %r: its conf folder is not mounted on this host" % c)
        with open(yaml_host, encoding="utf-8") as f:
            folder = agh_userfilters(f.read(), "/opt/adguardhome/work/userfilters")
        list_path = folder + "/" + LIST_NAME
        list_host = host_path(c, list_path)
        if not list_host:
            raise SetupError("AdGuard Home container %r: %s is not mounted on this host" % (c, folder))
        return agh_apply(files, cfg, yaml_host, list_path, list_host,
                         host_path(c, "/opt/adguardhome/work/data/filters"),
                         lambda: run(["docker", "stop", c]), lambda: run(["docker", "start", c]),
                         " (Docker %s)" % c)
    raise SetupError("AdGuard Home not found (no AdGuardHome.yaml, no adguardhome container)")


# ---------------------------------------------------------------- dnsmasq / Unbound

def setup_dnsmasq(files, cfg, first_run):
    if not os.path.isdir("/etc/dnsmasq.d"):
        raise SetupError("dnsmasq not found (no /etc/dnsmasq.d)")
    path = "/etc/dnsmasq.d/nrd-list.conf"
    n = write_list(files, "dnsmasq", path, cfg["days"], cfg["tld"])
    restarted = restart_service(["dnsmasq"])
    return "dnsmasq: %d domains in %s%s" % (n, path, "" if restarted else " (restart dnsmasq to apply)")


def setup_unbound(files, cfg, first_run):
    if os.path.isdir("/usr/local/etc/unbound.opnsense.d"):
        path = "/usr/local/etc/unbound.opnsense.d/nrd-list.conf"
        n = write_list(files, "unbound", path, cfg["days"], cfg["tld"])
        ok = shutil.which("configctl") and run(["configctl", "unbound", "restart"], check=False).returncode == 0
        return "OPNsense Unbound: %d domains in %s%s" % (n, path, "" if ok else " (restart Unbound to apply)")
    if os.path.isdir("/etc/unbound/unbound.conf.d"):
        path = "/etc/unbound/unbound.conf.d/nrd-list.conf"
        n = write_list(files, "unbound", path, cfg["days"], cfg["tld"])
        if shutil.which("unbound-checkconf"):
            r = run(["unbound-checkconf"], check=False)
            if r.returncode != 0:
                os.remove(path)  # never leave Unbound with a config it rejects
                raise SetupError("unbound-checkconf failed, list removed: " + r.stdout.strip()[-300:])
        ok = (shutil.which("unbound-control") and run(["unbound-control", "reload"], check=False).returncode == 0) \
            or restart_service(["unbound"])
        return "Unbound: %d domains in %s%s" % (n, path, "" if ok else " (reload Unbound to apply)")
    raise SetupError("Unbound config folder not found (OPNsense or /etc/unbound/unbound.conf.d)")


SETUP = {"pihole": setup_pihole, "adguard": setup_adguard,
         "dnsmasq": setup_dnsmasq, "unbound": setup_unbound}


# ---------------------------------------------------------------- schedule

def install_schedule(cfg, script):
    with open(CONFIG_PATH + ".tmp", "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    os.chmod(CONFIG_PATH + ".tmp", 0o600)
    os.replace(CONFIG_PATH + ".tmp", CONFIG_PATH)
    if not os.path.isdir(os.path.dirname(CRON_PATH)):
        return "settings saved to %s; no /etc/cron.d here, run it daily yourself" % CONFIG_PATH
    python = sys.executable or "/usr/bin/env python3"
    line = ("%d 11 * * * root %s %s --config %s >> /var/log/nrd-list-downloader.log 2>&1\n"
            % (random.randint(0, 59), python, script, CONFIG_PATH))
    if os.path.exists(CRON_PATH):
        with open(CRON_PATH, encoding="utf-8") as f:
            old = f.read()
        if (" %s --config %s " % (script, CONFIG_PATH)) in old:
            return "daily update already scheduled in " + CRON_PATH
    with open(CRON_PATH, "w", encoding="utf-8") as f:
        f.write("# nrd-list-downloader: daily newly registered domains list (UTC 11:xx on UTC hosts)\n")
        f.write("SHELL=/bin/sh\nPATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin\n")
        f.write(line)
    os.chmod(CRON_PATH, 0o644)
    return "daily update scheduled in " + CRON_PATH


# ---------------------------------------------------------------- main

def main(argv=None):
    p = argparse.ArgumentParser(
        description="Rolling newly registered domains (NRD) list for Pi-hole, AdGuard Home, "
                    "dnsmasq, Unbound and hosts, from the DomainKits API.",
        epilog="Example: sudo python3 nrd_downloader.py dk_xxx 3 pihole")
    p.add_argument("args", nargs="*", metavar="KEY DAYS TOOL",
                   help="API key, days, tool (pihole, adguard, dnsmasq, unbound, hosts, plain)")
    p.add_argument("--key", help="DomainKits API key (or set DOMAINKITS_API_KEY)")
    p.add_argument("--days", type=int, help="days to keep (default 3; your plan sets the maximum)")
    p.add_argument("--format", help="tool / output format (default pihole)")
    p.add_argument("--tld", help="one TLD only, e.g. com (default all TLDs)")
    p.add_argument("--output", help="only write the list to this file; do not touch the blocker")
    p.add_argument("--cache-dir", help="where daily files are kept")
    p.add_argument("--config", help="read settings from this JSON file (written by the first run)")
    p.add_argument("--no-schedule", action="store_true", help="do not install the daily cron job")
    p.add_argument("--version", action="version", version=__version__)
    a = p.parse_args(argv)

    cfg = {}
    if a.config:
        with open(a.config, encoding="utf-8") as f:
            cfg = json.load(f)
    pos = list(a.args)
    if len(pos) == 3:
        cfg["key"], cfg["days"], cfg["format"] = pos
    elif len(pos) == 2:
        cfg["days"], cfg["format"] = pos
    elif len(pos) == 1:
        cfg["format"] = pos[0]
    elif pos:
        p.error("expected: KEY DAYS TOOL")
    for k in ("key", "days", "format", "tld", "cache_dir"):
        v = getattr(a, k)
        if v is not None:
            cfg[k] = v
    cfg.setdefault("key", os.environ.get("DOMAINKITS_API_KEY"))
    cfg.setdefault("days", 3)
    cfg.setdefault("format", "pihole")
    cfg.setdefault("tld", None)

    try:
        cfg["days"] = int(cfg["days"])
    except ValueError:
        p.error("days must be a number")
    fmt = FORMAT_ALIASES.get(str(cfg["format"]).lower(), str(cfg["format"]).lower())
    if fmt not in FORMATS:
        p.error("unknown tool %r; use one of: %s" % (cfg["format"], ", ".join(sorted(FORMATS))))
    cfg["format"] = fmt
    if not cfg["key"]:
        p.error("no API key: give it as the first argument (free key at https://domainkits.com)")
    if not 1 <= cfg["days"] <= 90:
        p.error("days must be between 1 and 90")
    if cfg["tld"]:
        cfg["tld"] = cfg["tld"].lower().lstrip(".")

    setup = a.output is None and fmt in SETUP
    if setup and not is_root():
        p.error("setting up %s needs root: run it with sudo (or use --output FILE to only write a list)" % fmt)
    cache_dir = cfg.get("cache_dir") or (SYSTEM_CACHE if setup else "nrd-cache")

    try:
        files = download(cfg["key"], cfg["days"], cfg["tld"], cache_dir)
        if not files:
            log("no daily files available yet; nothing changed")
            return 1
        if setup:
            log(SETUP[fmt](files, cfg, a.config is None))
            if not a.config and not a.no_schedule:
                cfg["cache_dir"] = cache_dir
                log(install_schedule(cfg, os.path.abspath(sys.argv[0])))
        else:
            output = a.output or "nrd-%s.txt" % fmt
            n = write_list(files, fmt, output, cfg["days"], cfg["tld"])
            log("wrote %d domains from %d day(s) to %s" % (n, len(files), output))
    except (ApiError, SetupError, OSError) as e:
        log("error: %s" % e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
