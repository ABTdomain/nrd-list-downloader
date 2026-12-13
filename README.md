# Newly Registered Domains (NRD) List Downloader

Newly registered domains (NRD) list for Pi-hole, AdGuard Home, hosts, dnsmasq and Unbound, updated daily.

Many phishing, scam and malware domains are used within days of registration. Blocking domains registered in the last few days is a simple, effective layer on top of your normal blocklists.

This downloader fetches the daily newly registered domains feed from the [DomainKits](https://domainkits.com) API, keeps the last N days (rolling), and writes the NRD list in the format your blocker reads. One Python file, no dependencies.

```sh
python3 nrd_downloader.py --key dk_xxx --days 3 --format pihole
```

## API key

1. Create a free account at [domainkits.com](https://domainkits.com).
2. Copy your API key (it starts with `dk_`).
3. Pass it with `--key`, or set the `DOMAINKITS_API_KEY` environment variable.

How many days you can keep depends on your plan: Free 3 days, Lite 15, Premium 30.

## Options

| Option | Default | Meaning |
|---|---|---|
| `--key` | `$DOMAINKITS_API_KEY` | Your DomainKits API key |
| `--days` | `3` | Days of newly registered domains to keep |
| `--format` | `pihole` | `pihole`, `adguard`, `hosts`, `dnsmasq`, `unbound`, `plain` |
| `--output` | `nrd-<format>.txt` | Output file |
| `--cache-dir` | `nrd-cache` | Where the daily files are kept between runs |
| `--tld` | all TLDs | Only one TLD, e.g. `com` |

| Format | Line | Use with |
|---|---|---|
| `pihole` | `example.com` | Pi-hole |
| `plain` | `example.com` | Technitium, Blocky, anything that reads one domain per line |
| `adguard` | `\|\|example.com^` | AdGuard Home, AdGuard DNS (blocks subdomains too) |
| `hosts` | `0.0.0.0 example.com` | hosts file |
| `dnsmasq` | `address=/example.com/#` | dnsmasq, OpenWrt |
| `unbound` | `local-zone: "example.com." always_nxdomain` | Unbound, pfSense, OPNsense |

## Pi-hole blocklist

```sh
sudo mkdir -p /opt/nrd && cd /opt/nrd
sudo curl -O https://raw.githubusercontent.com/ABTdomain/nrd-list-downloader/main/nrd_downloader.py
sudo python3 nrd_downloader.py --key dk_xxx --days 3 --format pihole --output /opt/nrd/nrd-pihole.txt --cache-dir /opt/nrd/cache
```

In the Pi-hole web interface, go to **Lists**, add `file:///opt/nrd/nrd-pihole.txt` and run **Update Gravity**.

**Pi-hole in Docker:** the container has no Python, so run the downloader on the host, mount the folder into the container (`-v /opt/nrd:/opt/nrd:ro`) and add the same `file:///opt/nrd/nrd-pihole.txt`. Update gravity with `docker exec pihole pihole -g`.

## AdGuard Home

AdGuard Home only reads local files inside its `userfilters` folder (the `safe_fs_patterns` setting), so write the list there:

```sh
sudo mkdir -p /opt/AdGuardHome/userfilters
sudo python3 nrd_downloader.py --key dk_xxx --days 3 --format adguard --output /opt/AdGuardHome/userfilters/nrd-adguard.txt --cache-dir /opt/nrd/cache
```

Go to **Filters → DNS blocklists → Add blocklist → Add a custom list** and enter `/opt/AdGuardHome/userfilters/nrd-adguard.txt`. In the official Docker image the folder is `/opt/adguardhome/work/userfilters/`. AdGuard Home re-reads the file on its filter update interval, or click **Check for updates**.

The `||example.com^` rules also block subdomains.

## hosts

```sh
python3 nrd_downloader.py --key dk_xxx --days 1 --tld com --format hosts --output nrd-hosts.txt
```

For blockers that read hosts-format lists. A full list has over a million lines, which slows down an operating system's own hosts file; keep it small with `--tld` and `--days 1` if you use it there.

## dnsmasq / OpenWrt

```sh
python3 nrd_downloader.py --key dk_xxx --days 3 --format dnsmasq --output /etc/dnsmasq.d/nrd.conf
```

Then restart dnsmasq. `address=/example.com/#` also blocks subdomains.

## Unbound / pfSense / OPNsense

```sh
python3 nrd_downloader.py --key dk_xxx --days 3 --format unbound --output /etc/unbound/nrd.conf
```

Add `include: /etc/unbound/nrd.conf` to the `server:` section and reload Unbound. Blocked names, including subdomains, return NXDOMAIN.

- **OPNsense:** write the file to `/usr/local/etc/unbound.opnsense.d/nrd.conf` (OPNsense includes every `.conf` file there) and restart Unbound.
- **pfSense:** write the file to `/var/unbound/nrd.conf` and put `server:` and `include: /var/unbound/nrd.conf` in **Services → DNS Resolver → Custom options**.

Unbound may log `duplicate local-zone` warnings for the few domains that appear on two days; they are harmless.

## Tested with

A real 3-day list (1,438,129 domains, December 2026) loads and blocks in Pi-hole v6.6 (FTL v6.9), AdGuard Home v1.0.2, dnsmasq 2.90 and Unbound 1.20.0. The OPNsense and pfSense paths follow their documentation and were not tested on those systems.

## Daily update (newly registered domains feed)

The daily file is published once a day, usually between 08:00 and 10:00 UTC. Each run downloads only the days it does not have yet and deletes days that fell out of the window, so one run a day after 10:00 UTC keeps the NRD list rolling. Example cron for Pi-hole (`sudo crontab -e`, here for a machine on UTC):

```cron
0 11 * * * DOMAINKITS_API_KEY=dk_xxx python3 /opt/nrd/nrd_downloader.py --days 3 --format pihole --output /opt/nrd/nrd-pihole.txt --cache-dir /opt/nrd/cache && pihole -g
```

For other blockers, use the same line with their `--format` and `--output`, and replace `pihole -g` with their reload command.

## Notes

- **False positives.** New domains include legitimate new businesses. Allow-list what you need in your blocker.
- **Size.** About 350,000 to 650,000 new domains per day across all TLDs (December 2026). 3 days is about 1.4 million entries, a 24 MB Pi-hole list; use `--tld com` (about 130,000 a day) or fewer days on small devices.
- **Your key stays local.** It is sent only to the DomainKits API, never to the file host. Prefer the environment variable over `--key` on shared machines.
- **Data.** See the [API docs](https://domainkits.com/dev/api-docs).

## Related

- [newly-registered-domains](https://github.com/ABTdomain/newly-registered-domains): hourly .com sample
- [DomainKits](https://domainkits.com): newly registered, expiring and deleted domain data

## License

MIT
