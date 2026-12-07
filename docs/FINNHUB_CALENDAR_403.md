# Handling Finnhub Economic Calendar HTTP 403 & Ensuring Robust News Coverage

This guide explains why the Finnhub Economic Calendar returns `HTTP 403` on free or standard API keys, how SokoSweep handles it safely, and how to maintain precise news lockouts without upgrading your subscription.

## 1. Finnhub News vs. Economic Calendar (403 Explanation)
- **News API (`/api/v1/news?category=forex`):** Works normally on standard and free Finnhub keys. This powers `sentiment_engine.py` to analyze real-time forex and financial news sentiment for currency pairs and crypto.
- **Economic Calendar (`/api/v1/calendar/economic`):** Requires a paid, higher-tier Finnhub subscription. Accessing it with a free key results in an **HTTP 403 Forbidden** error.

SokoSweep handles this gracefully: `fundamental_engine.py` catches the `403` error, logs that the calendar feed is restricted on that key, and **treats the calendar as unavailable rather than fabricating a false news lockout**. Market scans and trade decisions continue normally without being falsely blocked.

---

## 2. Solutions for Robust News Impact & Calendar Locking

### Method A: Use Free Public RSS Feeds (Built-in)
`sentiment_engine.py` automatically scrapes public financial RSS feeds (`Investing.com` and `ForexFactory`) alongside Finnhub news. This provides robust news sentiment coverage across both Forex and Crypto assets (including Bitcoin, Ethereum, and Solana) without depending on a paid calendar subscription.

### Method B: Zero-Cost Local Calendar CSV Override (`data/reference/calendar.csv`)
If you want precise economic calendar news lockouts (such as NFP, FOMC, and CPI rate decisions) without upgrading your Finnhub key:
1. Create a reference folder and CSV file at `data/reference/calendar.csv`.
2. Format it with upcoming high-impact event release timestamps in UTC:
   ```csv
   timestamp_utc,event,currency,impact
   2026-12-07T13:30:00+00:00,Non-Farm Payrolls,USD,high
   2026-12-08T19:00:00+00:00,FOMC Rate Decision,USD,high
   ```
3. `fundamental_engine.py` automatically checks for `data/reference/calendar.csv` first. When present, it completely bypasses Finnhub's restricted calendar endpoint, eliminates the `403` log warning, and enforces the mandatory 90-minute before / 30-minute after `NEWS_LOCKOUT` (`HOLD`) safety window.

### Method C: Upgrade Finnhub API Key or Add `FINNHUB_CALENDAR_API_KEY`
If you acquire an API key that is explicitly entitled to the Economic Calendar endpoint:
1. Add it to your `.env` file (and GitHub Actions Secrets) as `FINNHUB_CALENDAR_API_KEY`.
2. SokoSweep will use `FINNHUB_CALENDAR_API_KEY` exclusively for fetching official high-impact calendar release dates while continuing to use `FINNHUB_API_KEY` for real-time news sentiment.
