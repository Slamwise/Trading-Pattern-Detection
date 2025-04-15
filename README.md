# Trading Pattern Detection (Python)

A Python application for connecting to the Interactive Brokers (IBKR) API to monitor market data and detect trading patterns.

## Features (Planned)

- Connection to IBKR TWS/Gateway API.
- Real-time and historical market data retrieval.
- Stock screening capabilities.
- Trading pattern detection (e.g., "h pattern", "30 minute pivot").
- Alerting mechanism.

## Setup

1.  Ensure you have Python 3 installed.
2.  Clone this repository.
3.  Create a virtual environment (optional but recommended):
    ```bash
    python -m venv venv
    source venv/bin/activate  # On Windows use `venv\Scripts\activate`
    ```
4.  Install dependencies:
    ```bash
    pip install -r requirements.txt
    ```
5.  Copy `.env.example` to `.env` and fill in your IBKR connection details (Host, Port, Client ID).
6.  Ensure IBKR TWS or IB Gateway is running and configured for API access.
7.  Run the main application script (to be created).

## Requirements

- Python 3.x
- `ibapi` library
- `python-dotenv` library
- Interactive Brokers account with TWS or IB Gateway running.
- API permissions enabled in TWS/Gateway.

## Configuration

Configuration is managed via the `.env` file. See `.env.example` for details.

## License

(Specify your license, e.g., MIT) 