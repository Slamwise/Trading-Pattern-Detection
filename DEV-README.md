# Trading Pattern Detection System - Developer README

This document provides a technical overview of the Trading Pattern Detection System, intended for developers who want to understand, modify, or reimplement the application, potentially in a different language like Python.

## 1. Overview

This application connects to the Interactive Brokers (IBKR) Trader Workstation (TWS) or IB Gateway API to:
1.  **Screen** for stocks based on configurable criteria (market cap, volume, price).
2.  **Monitor** real-time market data for selected stocks.
3.  **Detect** predefined trading patterns using technical analysis.
4.  **Send alerts** when patterns are detected.
5.  Provide a basic **web API** to manage monitored stocks and check system health.

## 2. Features

*   Real-time connection to IBKR API.
*   Configurable stock screener to identify potential trading candidates.
*   Monitoring of multiple stocks concurrently.
*   Detection of technical trading patterns using standard indicators and candlestick analysis.
*   Configurable alerting system (e.g., console logs, email).
*   RESTful API for interaction and monitoring.
*   Persistent logging.
*   Potential use of a local database (like SQLite) for data caching or logging.

## 3. Architecture

The application follows a modular structure, typically orchestrated by a main application entry point:

1.  **Initialization:** Loads configuration (e.g., from environment variables or a config file), sets up a web server framework and necessary middleware (like request parsing, serving static files if a UI exists).
2.  **IBKR Connection Module:** Establishes and manages the connection to TWS/Gateway using a suitable IBKR API client library. Handles data subscriptions (market data, historical data) and potentially order requests. Needs robust error handling and reconnection logic.
3.  **Stock Screener Module:** Periodically fetches or identifies a universe of stocks (source could be external APIs, files, or based on IBKR data) and filters them based on criteria defined in the configuration (e.g., market cap, volume, price). Outputs a list of stocks to be considered for monitoring.
4.  **Pattern Detection Engine:** This is the core logic unit. It manages the monitoring of individual stocks based on input from the screener or API requests.
    *   **Data Handling:** Receives real-time market data (ticks, bars) and potentially fetches historical data via the IBKR connection module.
    *   **Aggregation:** Aggregates raw data into relevant timeframes (e.g., 1-minute, 5-minute, 1-hour, daily candles).
    *   **Indicator Calculation:** Uses a technical analysis library to compute various indicators based on the aggregated data (e.g., Moving Averages, RSI, MACD, Bollinger Bands, Volume Profiles, etc.).
    *   **Pattern Logic:** Implements specific, predefined rules based on indicator values, price action, and candlestick patterns (e.g., SMA crossover, RSI divergence, Engulfing pattern, Doji). This might involve separate modules or functions for each pattern type.
    *   **State Management:** Maintains the necessary state for each monitored stock (e.g., recent indicator values, historical data snippets).
    *   **Event Triggering:** When a pattern's conditions are met, it triggers an event or calls the Alert System.
5.  **Alert System Module:** Receives pattern detection events (containing stock symbol, pattern type, relevant data). Formats and dispatches alerts via configured channels (e.g., console logging, email, potentially SMS, Slack, Telegram).
6.  **API Endpoints:** Defines routes using the web framework to allow external interaction (health checks, retrieving monitored stocks, adding/removing stocks from monitoring).
7.  **Utilities:** Contains shared helper modules like logging, configuration management, data formatting, etc.
8.  **Data Storage:** May utilize a local database (like SQLite) or files for storing historical data chunks, detected pattern logs, or configuration.
9.  **Logging:** Implements system-wide logging to track events, errors, and debug information, typically writing to console and/or rotating log files.

## 4. Conceptual Technology Stack

A potential implementation (like the original Node.js version or a Python equivalent) would involve:

*   **Runtime:** A suitable backend runtime (e.g., Node.js, Python).
*   **Package Manager:** (e.g., npm, pip).
*   **Web Framework:** To handle API requests (e.g., Express.js, Flask, FastAPI).
*   **IBKR API Client:** A library to interact with the TWS/Gateway API.
*   **Configuration Management:** Mechanism for handling environment variables or config files.
*   **HTTP Request Library:** For interacting with external APIs (e.g., for screening).
*   **Technical Analysis Library:** Crucial for calculating indicators (e.g., `technicalindicators` in JS, `TA-Lib`, `pandas-ta` in Python).
*   **Logging Library:** For structured logging.
*   **Alerting Libraries:** For different channels (e.g., email library, libraries for Slack/Telegram APIs).
*   **Database Client:** If using a local database (e.g., SQLite driver).
*   **Development Tools:** Process manager for auto-reloading, testing framework.

## 5. Setup & Configuration (Conceptual)

**Prerequisites:**

*   Chosen Runtime Environment (e.g., Node.js, Python) and Package Manager.
*   Access to Interactive Brokers TWS or IB Gateway with the API enabled and configured (correct port, trusted IPs).

**General Steps:**

1.  **Obtain the Code:** Clone or download the source code.
2.  **Install Dependencies:** Use the package manager to install required libraries.
3.  **Configure Environment:**
    *   Set up a configuration file or environment variables. Key parameters include:
        *   IBKR connection details (Host, Port, Client ID).
        *   Paper/Live Trading flag.
        *   Screener criteria (Min Market Cap, Volume, Price, Max Stocks to monitor).
        *   Pattern detection parameters (e.g., time intervals, specific indicator settings).
        *   Alerting configuration (enable flags, API keys/credentials for email/other services).

## 6. Running the Application (Conceptual)

1.  **Ensure IBKR TWS or Gateway is running** and accepting API connections.
2.  **Start the main application script** using the runtime environment.
3.  Monitor logs for connection status, screener results, monitored stocks, and detected pattern alerts.

## 7. Project Structure (Conceptual)

A typical structure might look like this:

```
.
├── config/ or .env       # Configuration files or environment variable setup
├── data/                 # Data storage (e.g., DBs, cached files)
├── logs/                 # Log files
├── requirements.txt or package.json # Dependencies
├── scripts/              # Utility scripts (optional)
├── src/ or app/          # Main application source code
│   ├── api/              # External API interaction (IBKR, others)
│   ├── alerts/           # Alerting logic and integrations
│   ├── patterns/         # Pattern detection logic, indicator calculations
│   ├── screener/         # Stock screening logic
│   ├── core/ or services/ # Core application logic, orchestration
│   ├── utils/            # Utility functions (logging, etc.)
│   └── main.py or index.js # Application entry point, web server setup
├── tests/                # Unit and integration tests
└── README.md             # Project documentation
```
*(Note: The `DEV-README.md` is this file, providing developer-specific details).*

## 8. API Endpoints (Conceptual)

A web API would likely expose endpoints like:

*   **`GET /health`**: Checks system status (e.g., IBKR connection, number of monitored stocks).
*   **`GET /stocks/monitored`**: Lists stocks currently being monitored for patterns.
*   **`POST /stocks/monitor`**: Requests the system to start monitoring a new stock symbol. Requires the symbol in the request body.
*   **`POST /stocks/unmonitor`**: Requests the system to stop monitoring a stock symbol. Requires the symbol in the request body.
*   **`GET /patterns/detected`**: (Optional) Retrieves a log of recently detected patterns.
*   **`GET /config`**: (Optional) Shows current configuration settings (be careful about exposing sensitive data).

Responses should use standard HTTP status codes and provide JSON bodies with success/error status and relevant data or messages.

## 9. Core Modules Deep Dive (Conceptual)

*   **IBKR API Module:** Needs to handle asynchronous events from the IBKR API (ticks, historical data results, errors, connection status changes). It should translate these into a format usable by other modules. Key functions: connect, disconnect, subscribe market data, request historical data, handle errors.
*   **Screener Module:** Defines the logic for selecting stocks. This could be simple (filtering based on volume/price from IBKR) or complex (using external APIs for fundamental data, technical scans, or news sentiment). Runs periodically or on demand.
*   **Pattern Detection Engine:**
    *   **Input:** Receives stock symbols to monitor and market data (real-time or historical).
    *   **Processing:**
        1.  Maintains data structures (e.g., time series, Pandas DataFrames) for each stock's relevant timeframes.
        2.  Updates these structures with incoming data.
        3.  On each update (or periodically), recalculates required technical indicators using a TA library.
        4.  Evaluates the rules for each configured pattern against the latest indicator values and price action.
        5.  Must handle edge cases like insufficient data for calculations.
    *   **Output:** Emits pattern detection events when rules are met.
*   **Alerting Module:** Acts as a dispatcher. Takes pattern events and routes them to configured output channels (logging, email, etc.), formatting the message appropriately for each channel.
*   **Data Storage Module:** Provides an interface for potentially caching historical data fetched from IBKR (to avoid redundant requests) or logging pattern detections persistently.
*   **Logging Module:** Provides a consistent way to log messages with different severity levels (DEBUG, INFO, WARNING, ERROR) across the application, typically configured in the main initialization phase.

## 10. Configuration Details (Conceptual)

Configuration is key to adapting the system:

*   **IBKR:** Connection parameters are essential.
*   **Screener:** Filters determine the pool of stocks the system considers.
*   **Patterns:** Parameters for indicators (e.g., lengths for moving averages, levels for RSI) and the specific patterns to activate are crucial for the strategy.
*   **Alerts:** Define *how* and *where* notifications are sent.

## 11. Potential Improvements / Future Work

*(These are general ideas applicable regardless of language)*
*   **More Patterns:** Implement a wider variety of technical and potentially fundamental patterns.
*   **Web UI:** Develop a front-end for visualization and control.
*   **More Alert Channels:** Integrate services like Slack, Telegram, SMS.
*   **Backtesting Framework:** Add capability to test strategies on historical data.
*   **Order Execution:** (Use with caution!) Integrate automated order placement via IBKR API.
*   **Database Integration:** Implement robust storage for historical data, trades, logs.
*   **Machine Learning:** Explore ML models for pattern prediction or dynamic parameter tuning.
*   **Enhanced Error Handling & Resilience:** Improve robustness against API errors, network issues.
*   **Testing:** Comprehensive unit, integration, and potentially end-to-end tests.

## 12. Contributing

*(Add contribution guidelines if applicable).*

## 13. License

*(Specify project license).* 