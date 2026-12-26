# Funding attribution

Supply --batch03 DIR, --batch04 FILE, --batch05 FILE and --funds DIR.
The funding directory holds one subdirectory per symbol with the original
funding-manifest.json, archives, funding.csv and optional funding-api.json.
The fixed UTC schedule uses Batch 03 hours or defaults to eight.

--fee is bps per fill. --finance, --borrow and --capital are simple annual
bps on a 365-day basis. Long spot is fully financed. Short spot borrow
accrues in base units valued at exit. Capital is an effective annual cost
on entry spot notional. No interest is credited on sale proceeds.

For each leg, signed funding in bps equals 10000 times signed payments per
base unit divided by entry spot. Average both symbols for a spread. Need
is the signed funding required to break even after costs. Net equals
funding minus need. A missing schedule, missing required mark, insufficient
bracketing or payment within five seconds of a boundary leaves net unknown.

The console shows the longest hold. Net-all requires complete coverage.
Net-covered uses only complete observations. Reasons count incomplete legs.
Hit and unhit use the retrospective Batch 05 label. Observations overlap.
This is an offline sensitivity study with no execution path.
