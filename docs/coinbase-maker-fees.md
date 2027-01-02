# Coinbase weekly v2 maker fee evidence

The offline pilot review covered three completed BTC-USD post-only buys.
Two filled once and one filled in ten parts. All twelve fills carried
the MAKER indicator. Under a USD commission assumption, every fill,
each order and the combined sample measured exactly 50 bp.

The USD debit less gross execution value matched the reported commission
on each order. BTC credits matched the filled quantities. None of the
twelve fills explicitly labeled its commission currency as USD. The
wallet comparison supports the USD assumption but cannot prove it.

Treat the ten parts as one order for execution analysis. The three buys
provide limited evidence for the entry fee. They cannot establish a
current fee tier, sell or taker charges, unfilled order frequency, the
5 bp adverse move or execution at an hourly open. Weekly v2 stays frozen.
No strategy results or trading authorization follow from this audit.

## Offline regression

Run python -m dirac_research.weekly_fees with python/src on PYTHONPATH.
The fixture uses invented identifiers and amounts in millionths of a
dollar under the USD assumption. Only unique fills are accepted.
The pooled rate is 10000 times total commission divided by total gross.
Compare each fill before rounding. Moving 100 units of commission between
two equal fills produces 49 and 51 bp while all order rates stay at 50 bp.
Private source records and hashes remain outside Git.
