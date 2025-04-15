# Trading Pattern Detection

A monitoring system for detecting specific stock patterns using the Interactive Brokers (IBKR) API.

## Features

- Monitors top 25 stocks based on volume, volatility, and market cap
- Detects the following patterns:
  - "h pattern": Candlestick pattern shaped like lowercase h, indicating a likely break below
  - "30 minute pivot": Two inside 30-minute candles followed by a high volume break in either direction
- Sends alerts when patterns are detected
- Uses IBKR API for real-time market data
- Stores historical price data in SQLite database for efficient memory usage

## Setup

1. Clone this repository
2. Install dependencies: `npm install`
3. Copy `.env.example` to `.env` and fill in your IBKR API credentials
4. Start Interactive Brokers TWS or IB Gateway
5. Run the application: `npm start`

## Requirements

- Node.js 14+
- Interactive Brokers account with TWS or IB Gateway running
- API permissions enabled in TWS/Gateway
- SQLite (included with dependency)

## Configuration

Edit the `.env` file to configure:
- IBKR API connection details
- Stock screening parameters
- Alert settings

## Data Storage

The application stores all candlestick data in a SQLite database located in the `data/` directory:
- Historical price data is saved automatically
- Database is cleaned up daily, removing data older than 3 days
- No manual database maintenance required

## License

MIT 