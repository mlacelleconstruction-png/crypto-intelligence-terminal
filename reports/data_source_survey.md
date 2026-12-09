# Data source survey (verified live 2026-12-08, no API keys)

Each endpoint was called for BTC 5m candles starting 80 days in the past.

| Source | Endpoint | Observed | Verdict for 80 days @ 5m |
|---|---|---|---|
| Binance spot | `GET api.binance.com/api/v3/klines` | 1,000 candles/request, paginates back to 80 days and beyond; includes quote volume, trade count, taker-buy volume | **Primary**. Bulk archive also at `data.binance.vision` (HTTP 200) |
| Bybit spot | `GET api.bybit.com/v5/market/kline` | 1,000 candles/request, reached 2026-09-20 | Fallback (`data.source = "bybit_spot"`) |
| OKX | `GET www.okx.com/api/v5/market/history-candles` | 100 candles/request, worked | Possible extra fallback (not implemented) |
| Crypto.com | `GET api.crypto.com/exchange/v1/public/get-candlestick` | 300 candles/request with start/end, reached 2026-09-20 | Possible fallback (not implemented) |
| Kraken | `GET api.kraken.com/0/public/OHLC` | returned 721 candles, oldest 2026-12-06 — only the latest ~720 | Too shallow. Candidate for Phase 2 live data |
| Hyperliquid | `POST api.hyperliquid.xyz/info` `candleSnapshot` | returned 5,000 candles, oldest 2026-11-21 (~17 days) | Too shallow. Candidate for Phase 2 live data / perps |

Notes
* Binance's public API is geo-restricted in some jurisdictions. It was reachable from this machine;
  if it ever is not, set `data.source = "bybit_spot"`.
* Only completed candles are stored (the still-forming candle is dropped).
* Spreads and order-book depth are **not** available from candles; the backtester uses configured
  assumptions until order-book snapshots are recorded (Phase 2).
