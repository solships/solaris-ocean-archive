# System audit

*2026-12-26 13:26 UTC*

## Worth knowing

- **domain serves the site**: currentsolaris.com resolves but will not serve: URLError. The nameservers read failed-whois-verification, verify-contact-details, so the registrar has suspended it pending ICANN contact verification. Click the Namecheap email, then point an A record at 76.76.21.21.

## Everything checked

| check | state | detail |
|---|---|---|
| site reachable | ok | https://currentsolaris.vercel.app responded |
| site shows a current bulletin | ok | today's or yesterday's date present |
| domain serves the site | warn | currentsolaris.com resolves but will not serve: URLError. The nameservers read failed-whois-verification, verify-contact-details, so the registrar has suspended it pending ICANN contact verification. Click the Namecheap email, then point an A record at 76.76.21.21. |
| NDBC stations alive | ok | 39/39 responding |
| live ocean state fresh | ok | self-reported fetch 0.4h ago (2026-12-26 13:00 UTC) |
| regions reporting | ok | 0 of 13 regions have nothing to report |
| state matches the instruments | ok | 0 regions claim no reading, and 5 genuinely hold no stations |
| no false silence | ok | no region is being called quiet without data |
| OSMC backfill source | ok | 505 Indian Ocean observations in the last 18h |
| hydrophones live | ok | 7/10 streaming now (rpi_orcasound_lab, rpi_bush_point, rpi_port_townsend, rpi_north_sjc, rpi_andrews_bay, rpi_sunset_bay, rpi_point_robinson) |
| hydrophone network | ok | nodes stopped at different times, which is ordinary attrition |
| archive rows | ok | 241,812 daily region rows |
| sea ice record current | ok | 31,882 rows, latest 2026-12-24 (2d old) |
| backfill progress | ok | 1404 region-months hold data, 0 proven empty, 0 recorded empty without proof, 0 failed |
| every region has a record | ok | all regions hold rows |
| region coverage | ok | no gaps |
