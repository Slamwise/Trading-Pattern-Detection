# Trading Pattern Detection

Automated stock screener and technical pattern detector using the Interactive Brokers API.

## What It Does

Connects to IBKR TWS/Gateway, screens a universe of ~60 stocks by fundamental metrics (market cap, average volume, volatility, price range), then scans qualifying symbols across multiple timeframes for two algorithmic trading patterns:

**H-Pattern** -- Detects a sequence where price makes a high, pulls back, forms a lower high, then breaks below the pullback low. Uses a 4-candle window with a 10%-of-range tolerance for approximate matching.

**30-Minute Pivot** -- Identifies two consecutive inside bars (candles entirely within a prior candle's range) followed by a high-volume breakout (>1.5x average volume) in either direction. Designed for intraday momentum entries.

Detected signals are stored in SQLite with symbol, date, pattern type, timeframe, and status for later review.

## Tech Stack

- Python 3, Interactive Brokers `ibapi`
- pandas, numpy for data processing
- SQLite for signal persistence
- Threading for async IBKR event handling
- Configurable via `.env` (host, port, client ID)

## Setup

```bash
git clone https://github.com/Slamwise/Trading-Pattern-Detection.git
cd Trading-Pattern-Detection
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### Prerequisites

- Interactive Brokers account with market data subscriptions
- TWS or IB Gateway running with API access enabled (Edit > Global Configuration > API > Settings)
- Configure connection in `.env`:
  ```
  IB_HOST=127.0.0.1
  IB_PORT=7497
  IB_CLIENT_ID=1
  ```

### Run

```bash
python src/main.py
```

Output: tabulated summary of detected patterns printed to console, full log written to file, signals persisted to SQLite.

## Architecture

```
src/
  main.py       -- Entry point: connects to IBKR, runs screener, then pattern scan
  screener.py   -- Stock screener: filters by volume, volatility, market cap
  patterns.py   -- Pattern detection: H-pattern and 30-min pivot algorithms
```

## Status

Working prototype. Actively tested against live IBKR paper trading accounts.

## License

MIT
