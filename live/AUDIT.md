# System audit

*2026-12-31 14:44 UTC*

## Broken

- **NDBC stations alive**: 38/39 responding; dead: 46006

## Worth knowing

- **domain serves the site**: currentsolaris.com resolves but will not serve: URLError. The nameservers read failed-whois-verification, verify-contact-details, so the registrar has suspended it pending ICANN contact verification. Click the Namecheap email, then point an A record at 76.76.21.21.
- **hydrophones live**: 0/10 streaming now
- **hydrophone network**: 7 nodes stopped within the same minute, 7h ago. Independent machines do not fail together: the cause is upstream of the nodes, in the publishing pipeline or at Orcasound

## Everything checked

| check | state | detail |
|---|---|---|
| site reachable | ok | https://currentsolaris.vercel.app responded |
| site shows a current bulletin | ok | today's or yesterday's date present |
| domain serves the site | warn | currentsolaris.com resolves but will not serve: URLError. The nameservers read failed-whois-verification, verify-contact-details, so the registrar has suspended it pending ICANN contact verification. Click the Namecheap email, then point an A record at 76.76.21.21. |
| NDBC stations alive | critical | 38/39 responding; dead: 46006 |
| live ocean state fresh | ok | self-reported fetch 0.2h ago (2026-12-31 14:35 UTC) |
| regions reporting | ok | 0 of 13 regions have nothing to report |
| state matches the instruments | ok | 0 regions claim no reading, and 5 genuinely hold no stations |
| no false silence | ok | no region is being called quiet without data |
| OSMC backfill source | ok | 504 Indian Ocean observations in the last 18h |
| hydrophones live | warn | 0/10 streaming now |
| hydrophone network | warn | 7 nodes stopped within the same minute, 7h ago. Independent machines do not fail together: the cause is upstream of the nodes, in the publishing pipeline or at Orcasound |
| archive rows | ok | 241,812 daily region rows |
| sea ice record current | ok | 31,892 rows, latest 2026-12-29 (2d old) |
| backfill progress | ok | 1404 region-months hold data, 0 proven empty, 0 recorded empty without proof, 0 failed |
| every region has a record | ok | all regions hold rows |
| region coverage | ok | no gaps |
