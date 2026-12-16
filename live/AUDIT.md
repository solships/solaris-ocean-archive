# System audit

*2026-12-16 02:28 UTC*

## Broken

- **site shows a current bulletin**: no recent date on the homepage; the alias may be pinned to a stale build
- **live ocean state fresh**: self-reported fetch 15.7h ago (2026-12-15 10:46 UTC)

## Worth knowing

- **domain serves the site**: currentsolaris.com resolves but will not serve: URLError. The nameservers read failed-whois-verification, verify-contact-details, so the registrar has suspended it pending ICANN contact verification. Click the Namecheap email, then point an A record at 76.76.21.21.
- **hydrophones live**: 0/10 streaming now

## Everything checked

| check | state | detail |
|---|---|---|
| site reachable | ok | https://currentsolaris.vercel.app responded |
| site shows a current bulletin | critical | no recent date on the homepage; the alias may be pinned to a stale build |
| domain serves the site | warn | currentsolaris.com resolves but will not serve: URLError. The nameservers read failed-whois-verification, verify-contact-details, so the registrar has suspended it pending ICANN contact verification. Click the Namecheap email, then point an A record at 76.76.21.21. |
| live ocean state fresh | critical | self-reported fetch 15.7h ago (2026-12-15 10:46 UTC) |
| regions reporting | ok | 0 of 13 regions have nothing to report |
| no false silence | ok | no region is being called quiet without data |
| NDBC stations alive | ok | 39/39 responding |
| OSMC backfill source | ok | 376 Indian Ocean observations in the last 18h |
| hydrophones live | warn | 0/10 streaming now |
| archive rows | ok | 103,927 daily region rows |
| sea ice record current | ok | 31,862 rows, latest 2026-12-14 (2d old) |
| backfill progress | ok | 605 region-months built, 0 failed |
