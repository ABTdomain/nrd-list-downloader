# Newly Registered Domains (NRD) List Downloader

Newly registered domains (NRD) list for Pi-hole, AdGuard Home, dnsmasq, Unbound and hosts, updated daily. One command sets it up; nothing else to configure.

```sh
curl -O https://raw.githubusercontent.com/ABTdomain/nrd-list-downloader/main/nrd_downloader.py
sudo python3 nrd_downloader.py dk_xxx 3 pihole
```

That's it: your API key, how many days, and your blocker. The downloader fetches the daily newly registered domains feed from the [DomainKits](https://domainkits.com) API, finds your blocker, adds the NRD list to it, reloads it, and schedules a daily update so the list keeps rolling.

Many phishing, scam and malware domains are used within days of registration. Blocking domains registered in the last few days is a simple, effective layer on top of your normal blocklists.

One Python file, no dependencies (Python 3.8+).

## API key

1. Create a free account at [domainkits.com](https://domainkits.com).
2. Copy your API key (it starts with `dk_`) and use it as the first argument.

How many days you can keep depends on your plan: Free 3 days, Lite 15, Premium 30.

## Pi-hole blocklist

```sh
sudo python3 nrd_downloader.py dk_xxx 3 pihole
```

Works with Pi-hole installed on the machine or running in Docker (run the command on the Docker host). It writes `/etc/pihole/nrd-list.txt`, adds it to Pi-hole's **Lists** and updates gravity. The list shows up in the Pi-hole web interface like any other.

## AdGuard Home

```sh
sudo python3 nrd_downloader.py dk_xxx 3 adguard
```

Works with AdGuard Home installed on the machine, as a snap or in Docker (run the command on the Docker host). It writes the list into AdGuard Home's `userfilters` folder, adds it under **Filters → DNS blocklists** and reloads AdGuard Home. The `||example.com^` rules also block subdomains.

## hosts

```sh
python3 nrd_downloader.py dk_xxx 1 hosts --tld com
```

Writes `nrd-hosts.txt` in the current folder for blockers that read hosts-format lists. A full list has over a million lines, which slows down an operating system's own hosts file, so keep it small with `--tld` and few days if you use it there.

## dnsmasq / OpenWrt

```sh
sudo python3 nrd_downloader.py dk_xxx 3 dnsmasq
```

Writes `/etc/dnsmasq.d/nrd-list.conf` and restarts dnsmasq. Blocked names, including subdomains, answer `0.0.0.0`.

On OpenWrt, generate the file on another machine with `--output nrd-list.conf` and copy it to `/tmp/dnsmasq.d/`, or install `python3` on the router.

## Unbound / pfSense / OPNsense

```sh
sudo python3 nrd_downloader.py dk_xxx 3 unbound
```

On Debian, Ubuntu and Raspberry Pi OS it writes `/etc/unbound/unbound.conf.d/nrd-list.conf`, checks it with `unbound-checkconf` and reloads Unbound. On OPNsense it writes `/usr/local/etc/unbound.opnsense.d/nrd-list.conf` and restarts Unbound. Blocked names, including subdomains, return NXDOMAIN. If Unbound rejects the configuration, the list is removed again, so Unbound keeps running.

On pfSense, use `--output /var/unbound/nrd-list.conf` and add `include: /var/unbound/nrd-list.conf` under **Services → DNS Resolver → Custom options**.

## Daily update (newly registered domains feed)

The first run saves your settings to `/etc/nrd-list-downloader.json` (readable by root only) and adds a daily job in `/etc/cron.d/nrd-list-downloader` at 11:xx, after the daily file is published (08:00 to 10:00 UTC). Each run downloads only the new day, drops the day that fell out of the window and reloads your blocker. Downloaded files are kept in `/var/cache/nrd-list-downloader`.

To change the settings, run the command again with new values. To stop, delete `/etc/cron.d/nrd-list-downloader`.

## Options

| Option | Meaning |
|---|---|
| `KEY DAYS TOOL` | API key, days to keep, and `pihole`, `adguard`, `dnsmasq`, `unbound`, `hosts` or `plain` |
| `--tld com` | Only one TLD (about 130,000 .com domains a day) |
| `--output FILE` | Only write the list to a file; do not touch the blocker, no daily job |
| `--no-schedule` | Set up the blocker but do not add the daily job |
| `--cache-dir DIR` | Where downloaded daily files are kept |

The key can also come from the `DOMAINKITS_API_KEY` environment variable: `sudo -E python3 nrd_downloader.py 3 pihole`.

## Tested with

Real lists of up to 1,438,129 domains (December 2026), with the one command above:

- Pi-hole v6.6 (FTL v6.9), installed and in Docker
- AdGuard Home v1.0.2 in Docker, including the daily reload
- dnsmasq 2.90 and Unbound 1.20 on Debian 12

AdGuard Home installed natively or as a snap, OPNsense and pfSense follow their documented paths and were not tested on those systems.

## Notes

- **False positives.** New domains include legitimate new businesses. Allow-list what you need in your blocker.
- **Size.** About 350,000 to 650,000 new domains per day across all TLDs (December 2026). 3 days is about 1.4 million entries; on small devices use `--tld com` or fewer days.
- **Your key stays local.** It is sent only to the DomainKits API, never to the file host.
- **Data.** See the [API docs](https://domainkits.com/dev/api-docs).

## Related

- [newly-registered-domains](https://github.com/ABTdomain/newly-registered-domains): hourly .com sample
- [DomainKits](https://domainkits.com): newly registered, expiring and deleted domain data

## License

MIT
