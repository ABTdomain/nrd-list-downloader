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

## AdGuard Home

```sh
python3 nrd_downloader.py --key dk_xxx --days 3 --format adguard --output /opt/nrd/nrd-adguard.txt
```

Go to **Filters → DNS blocklists → Add blocklist → Add a custom list** and enter the file path `/opt/nrd/nrd-adguard.txt`. AdGuard Home re-reads it on its filter update interval.

## hosts

```sh
python3 nrd_downloader.py --key dk_xxx --days 3 --format hosts --output nrd-hosts.txt
```

Append `nrd-hosts.txt` to your hosts file, or point your hosts-file blocker at it.

## dnsmasq / OpenWrt

```sh
python3 nrd_downloader.py --key dk_xxx --days 3 --format dnsmasq --output /etc/dnsmasq.d/nrd.conf
```

Then restart dnsmasq.

## Unbound / pfSense / OPNsense

```sh
python3 nrd_downloader.py --key dk_xxx --days 3 --format unbound --output /var/unbound/nrd.conf
```

Add `include: /var/unbound/nrd.conf` to the `server:` section and reload Unbound.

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
