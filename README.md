# Newly Registered Domains (NRD) List Downloader

Newly registered domains list (NRD list) for Pi-hole, AdGuard Home, hosts, dnsmasq and Unbound, updated daily.

Many phishing, scam and malware domains are short-lived and often used soon after registration. Blocking domains registered in the last few days is a simple extra layer on top of your normal blocklists. It also blocks some legitimate new sites, so keep an allow-list (see Notes).

This downloader fetches the daily newly registered domains feed from the [DomainKits](https://domainkits.com) API, keeps the last N days (rolling), and writes the NRD list in the format your blocker reads. One Python file, Python 3.8+, standard library only.

```sh
curl -O https://raw.githubusercontent.com/ABTdomain/nrd-list-downloader/main/nrd_downloader.py
python3 nrd_downloader.py dk_xxx 3 pihole
```

That writes `nrd-pihole.txt`: the domains registered in the last 3 days, one per line. The sections below show where to put the file for each blocker.

## API key

1. Create a free account at [domainkits.com](https://domainkits.com).
2. Open your [Dashboard](https://domainkits.com/dashboard) and copy your API key (it starts with `dk_`).
3. Pass it as the first argument or with `--key`, or set the `DOMAINKITS_API_KEY` environment variable.

How many days you can keep depends on your plan, from 3 to 30 days; see the [API docs](https://domainkits.com/dev/api-docs). If you ask for more days than your plan allows, the program keeps the days it can download and logs a message.

## Options

| Option | Default | Meaning |
|---|---|---|
| `KEY DAYS TOOL` | | API key, days to keep, tool: `pihole`, `adguard`, `hosts`, `dnsmasq`, `unbound`, `plain` |
| `--key` | `$DOMAINKITS_API_KEY` | Your DomainKits API key |
| `--days` | `3` | Days of newly registered domains to keep |
| `--format` | `pihole` | `pihole`, `adguard`, `hosts`, `dnsmasq`, `unbound`, `plain` |
| `--output` | `nrd-<format>.txt` | Output file |
| `--cache-dir` | `nrd-cache` | Where the daily files are kept between runs |
| `--tld` | all TLDs | Only one TLD, e.g. `com` |

| Format | Line | Use with |
|---|---|---|
| `pihole` | `example.com` | Pi-hole |
| `plain` | `example.com` | Technitium, Blocky, anything that reads one domain per line (not tested) |
| `adguard` | `\|\|example.com^` | AdGuard Home (blocks subdomains too) |
| `hosts` | `0.0.0.0 example.com` | hosts file |
| `dnsmasq` | `address=/example.com/#` | dnsmasq |
| `unbound` | `local-zone: "example.com." always_nxdomain` | Unbound, pfSense, OPNsense |

## Pi-hole blocklist

Use the NRD list as a Pi-hole blocklist:

```sh
sudo mkdir -p /opt/nrd
sudo curl -o /opt/nrd/nrd_downloader.py https://raw.githubusercontent.com/ABTdomain/nrd-list-downloader/main/nrd_downloader.py
sudo python3 /opt/nrd/nrd_downloader.py dk_xxx 3 pihole --output /opt/nrd/nrd-pihole.txt --cache-dir /opt/nrd/cache
```

In the Pi-hole web interface, go to **Group Management > Lists**, add `file:///opt/nrd/nrd-pihole.txt`, then run **Tools > Update Gravity** (or `pihole -g`). Pi-hole blocks the listed domains themselves, not their subdomains.

To check it works, take a domain from the file and query it: `dig @<pihole-ip> <domain>` returns `0.0.0.0`.

**Pi-hole in Docker:** the image does not install Python, so run the downloader on the host, mount the folder into the container (`-v /opt/nrd:/opt/nrd:ro`) and add the same `file:///opt/nrd/nrd-pihole.txt`. Update gravity with `docker exec pihole pihole -g` (replace `pihole` with your container name).

## AdGuard Home

AdGuard Home only reads local files that match its `safe_fs_patterns` setting (by default its `userfilters` folder), so write the list there. Check `safe_fs_patterns` in your `AdGuardHome.yaml` if your install uses a different folder.

```sh
sudo mkdir -p /opt/nrd /opt/AdGuardHome/userfilters
sudo curl -o /opt/nrd/nrd_downloader.py https://raw.githubusercontent.com/ABTdomain/nrd-list-downloader/main/nrd_downloader.py
sudo python3 /opt/nrd/nrd_downloader.py dk_xxx 3 adguard --output /opt/AdGuardHome/userfilters/nrd-adguard.txt --cache-dir /opt/nrd/cache
```

Go to **Filters → DNS blocklists → Add blocklist → Add a custom list** and enter `/opt/AdGuardHome/userfilters/nrd-adguard.txt`.

**AdGuard Home in Docker:** the folder inside the official image is `/opt/adguardhome/work/userfilters/`. Mount a host folder there and write the list into it on the host:

```sh
docker run -d --name adguardhome -v /opt/nrd/userfilters:/opt/adguardhome/work/userfilters ... adguard/adguardhome
sudo python3 /opt/nrd/nrd_downloader.py dk_xxx 3 adguard --output /opt/nrd/userfilters/nrd-adguard.txt --cache-dir /opt/nrd/cache
```

Then add `/opt/adguardhome/work/userfilters/nrd-adguard.txt` as a custom list.

AdGuard Home has no reload command: it re-reads the file on its filter update interval (24 hours by default), or when you click **Check for updates**. Restarting AdGuard Home does not re-read it. The `||example.com^` rules also block subdomains.

## hosts

```sh
python3 nrd_downloader.py dk_xxx 1 hosts --tld com --output nrd-hosts.txt
```

For blockers that read hosts-format lists. A 3-day list for all TLDs has over a million lines, which can slow down the operating system's own hosts file (reported mainly on Windows); keep it small with `--tld` and `--days 1` if you use it there.

## dnsmasq

```sh
python3 nrd_downloader.py dk_xxx 3 dnsmasq --output /etc/dnsmasq.d/nrd.conf
```

Then restart dnsmasq. `address=/example.com/#` also blocks subdomains (they resolve to `0.0.0.0`). `/etc/dnsmasq.d` is read by default on Debian and Ubuntu; OpenWrt does not read it by default.

## Unbound / pfSense / OPNsense

```sh
python3 nrd_downloader.py dk_xxx 3 unbound --output /etc/unbound/nrd.conf
```

Add `include: /etc/unbound/nrd.conf` to the `server:` section and reload Unbound. Blocked names, including subdomains, return NXDOMAIN.

- **OPNsense:** write the file to `/usr/local/etc/unbound.opnsense.d/nrd.conf` (OPNsense includes every `.conf` file there), put `server:` on the first line of the file, and restart Unbound.
- **pfSense:** write the file to `/var/unbound/nrd.conf` and put `server:` and `include: /var/unbound/nrd.conf` in **Services → DNS Resolver → Custom options**.

## Tested with

Tested in Docker containers with a real 3-day list (1,438,129 domains, December 2026): Pi-hole v6.6 (FTL v6.9), AdGuard Home v1.0.2, dnsmasq 2.90 and Unbound 1.20.0 load the list and block the listed domains.

Not tested: native installs of AdGuard Home, OpenWrt, OPNsense, pfSense, Technitium, Blocky, and the hosts file of an operating system. The OPNsense and pfSense steps follow their documentation.

## Daily update

The newly registered domains feed is published once a day, usually between 08:00 and 10:00 UTC. Each run downloads only the days it does not have yet and deletes days that fell out of the window, so one run a day after 10:00 UTC keeps the NRD list rolling. Example cron for Pi-hole (`sudo crontab -e`, here for a machine on UTC):

```cron
0 11 * * * DOMAINKITS_API_KEY=dk_xxx python3 /opt/nrd/nrd_downloader.py 3 pihole --output /opt/nrd/nrd-pihole.txt --cache-dir /opt/nrd/cache && /usr/local/bin/pihole -g
```

For dnsmasq and Unbound, use the same line with their `--format` and `--output`, and replace `/usr/local/bin/pihole -g` with their restart or reload command. AdGuard Home needs no command after the download: it picks up the new file at its next update.

## Notes

- **False positives.** New domains include legitimate new businesses. Allow-list what you need in your blocker.
- **Size.** About 350,000 to 650,000 new domains per day across all TLDs (December 2026). 3 days is about 1.4 million entries; use `--tld com` (about 130,000 a day) or fewer days on small devices.
- **Your key stays local.** It is sent only to the DomainKits API, never to the file host. On shared machines, prefer the environment variable over passing the key on the command line (as an argument or with `--key`), which shows up in shell history and the process list.
- **Data.** See the [API docs](https://domainkits.com/dev/api-docs).

## Related

- [newly-registered-domains](https://github.com/ABTdomain/newly-registered-domains): hourly .com sample
- [DomainKits](https://domainkits.com): newly registered, expiring and deleted domain data

## License

MIT
