# News gating and sequential target review

## Economic news gate

A valid Finnhub response or a readable local `data/reference/calendar.csv` verifies the source,
even when it contains no relevant event. A high-impact event for either currency blocks the pair
from 90 minutes before until 30 minutes after its scheduled time. If credentials are missing, the
provider is denied, the request fails, or the response is malformed, the calendar is unknown: the
decision continues without a fabricated lockout and `calendar_note` reports `no lockout applied`.
Maintain `data/reference/calendar.csv` to restore event protection when the provider has no
calendar entitlement (for example a free Finnhub key that returns HTTP 403).

`--no-news` sets macro and headline sentiment inputs to neutral; it does not disable the calendar
gate. Training and historical backtests do not consult today's calendar because doing so would
introduce look-ahead information into historical decisions. Calendar status is cached briefly;
after cache expiry it must be verified again.

## Sequential reference targets

Directional signal review keeps its existing TP2 outcome definition: TP2 before the original stop
is a correct signal; a stop or completed holding-window expiry without TP2 is a loss. Separately,
the review API calculates a sequential target progression from candles strictly later than the
signal bar and marked completed:

1. Watch TP1 (1R).
2. After TP1, move the reference stop to entry on subsequent candles and watch TP2 (2R).
3. After TP2, watch TP3 (2.5R), then TP4 (4R).

Only the next target is considered at each step. If a completed candle touches both the active
stop and next target, stop-first is assumed because candle data does not show intrabar order. The
stage tracker ends on stop, TP4, or the configured holding-window limit. Its state is recomputed
from completed candle history; the TP2 outcome row remains unchanged.

These are analytical reference checkpoints, not live position management. The dashboard does not
detect broker positions, change stops, submit partial closes, or update OANDA orders. The current
execution path submits the order's configured TP2; a true broker-side TP1/TP2/TP3/TP4 management
strategy would require a separate execution and reconciliation implementation.
