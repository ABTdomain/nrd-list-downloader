# nrd-downloader

Keep a rolling blocklist of **newly registered domains** (NRDs) for Pi-hole, AdGuard Home, hosts files, dnsmasq or Unbound.

Many phishing, scam and malware domains are used within days of registration. Blocking domains registered in the last few days is a simple, effective layer on top of your normal blocklists.

nrd-downloader downloads the daily NRD files from the [DomainKits](https://domainkits.com) API, keeps the last N days (rolling), and writes them in the format your blocker reads. One Python file, no dependencies.

## Quick start

1. Create a free account at [domainkits.com](https://domainkits.com) and copy your API key.
2. Run:

```sh
curl -O https://raw.githubusercontent.com/ABTdomain/nrd-downloader/main/nrd_downloader.py
python3 nrd_downloader.py --key dk_xxx --days 3 --format pihole
```

This writes `nrd-pihole.txt` with all domains registered in the last 3 days, across all TLDs.

## Options

| Option | Default | Meaning |
|---|---|---|
| `--key` | `$DOMAINKITS_API_KEY` | Your DomainKits API key |
| `--days` | `3` | Days to keep. Your plan sets the maximum: Free 3, Lite 15, Premium 30 |
| `--format` | `pihole` | `pihole`, `adguard`, `hosts`, `dnsmasq`, `unbound`, `plain` |
| `--output` | `nrd-<format>.txt` | Output file |
| `--cache-dir` | `nrd-cache` | Where the daily files are kept between runs |
| `--tld` | all TLDs | Only one TLD, e.g. `com` |

Each run downloads only the days it does not have yet and deletes days that fell out of the window, so a daily run moves the list forward one day.

## Output formats

| Format | Line | Use with |
|---|---|---|
| `pihole` | `example.com` | Pi-hole |
| `plain` | `example.com` | Technitium, Blocky, anything that reads one domain per line |
| `adguard` | `\|\|example.com^` | AdGuard Home, AdGuard DNS (blocks subdomains too) |
| `hosts` | `0.0.0.0 example.com` | `/etc/hosts`, any hosts-file blocker |
| `dnsmasq` | `address=/example.com/#` | dnsmasq, OpenWrt |
| `unbound` | `local-zone: "example.com." always_nxdomain` | Unbound, OPNsense, pfSense |

## Pi-hole

```sh
sudo mkdir -p /opt/nrd && cd /opt/nrd
sudo curl -O https://raw.githubusercontent.com/ABTdomain/nrd-downloader/main/nrd_downloader.py
sudo python3 nrd_downloader.py --key dk_xxx --days 3 --format pihole --output /opt/nrd/nrd-pihole.txt
```

In the Pi-hole web interface, go to **Lists**, add `file:///opt/nrd/nrd-pihole.txt` and run **Update Gravity**.

Refresh every day with cron (`sudo crontab -e`):

```cron
30 9 * * * DOMAINKITS_API_KEY=dk_xxx python3 /opt/nrd/nrd_downloader.py --days 3 --format pihole --output /opt/nrd/nrd-pihole.txt --cache-dir /opt/nrd/cache && pihole -g
```

## AdGuard Home

```sh
python3 nrd_downloader.py --key dk_xxx --days 3 --format adguard --output /opt/nrd/nrd-adguard.txt
```

Go to **Filters → DNS blocklists → Add blocklist → Add a custom list** and enter the file path `/opt/nrd/nrd-adguard.txt`. Use the same cron line as above without `pihole -g`; AdGuard Home re-reads the list on its filter update interval.

## Unbound / OPNsense / pfSense

```sh
python3 nrd_downloader.py --key dk_xxx --days 3 --format unbound --output /var/unbound/nrd.conf
```

Add `include: /var/unbound/nrd.conf` to the `server:` section and reload Unbound.

## dnsmasq / OpenWrt

```sh
python3 nrd_downloader.py --key dk_xxx --days 3 --format dnsmasq --output /etc/dnsmasq.d/nrd.conf
```

Then restart dnsmasq.

## Notes

- **False positives.** New domains include legitimate new businesses. Allow-list what you need in your blocker.
- **Size.** About 200,000 to 350,000 new domains are registered per day across all TLDs. 3 days is roughly 1 million entries; use `--tld` or fewer days on small devices.
- **Your key stays local.** It is sent only to the DomainKits API. Prefer the `DOMAINKITS_API_KEY` environment variable over `--key` on shared machines.
- **Data.** Daily files and history depend on your DomainKits plan. See the [API docs](https://domainkits.com/dev/api-docs).

## Related

- [newly-registered-domains](https://github.com/ABTdomain/newly-registered-domains): hourly .com sample
- [DomainKits](https://domainkits.com): newly registered, expiring and deleted domain data

## License

MIT
