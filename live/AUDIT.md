# System audit

*2026-12-14 12:28 UTC*

## Worth knowing

- **domain serves the site**: currentsolaris.com resolves but will not serve: URLError. The nameservers read failed-whois-verification, verify-contact-details, so the registrar has suspended it pending ICANN contact verification. Click the Namecheap email, then point an A record at 76.76.21.21.

## Everything checked

| check | state | detail |
|---|---|---|
| site reachable | ok | https://currentsolaris.vercel.app responded |
| site shows a current bulletin | ok | today's or yesterday's date present |
| domain serves the site | warn | currentsolaris.com resolves but will not serve: URLError. The nameservers read failed-whois-verification, verify-contact-details, so the registrar has suspended it pending ICANN contact verification. Click the Namecheap email, then point an A record at 76.76.21.21. |
| live ocean state fresh | ok | written 0.0h ago |
| regions reporting | ok | 0 of 13 regions have nothing to report |
| no false silence | ok | no region is being called quiet without data |
| NDBC stations alive | ok | 39/39 responding |
| OSMC backfill source | ok | 408 Indian Ocean observations in the last 18h |
| hydrophones live | ok | 6/10 streaming now (rpi_orcasound_lab, rpi_bush_point, rpi_port_townsend, rpi_north_sjc, rpi_andrews_bay, rpi_sunset_bay) |
| archive rows | ok | 7,009 daily region rows |
| sea ice record current | ok | 31,858 rows, latest 2026-12-12 (2d old) |
| backfill progress | ok | 41 region-months built, 0 failed |
