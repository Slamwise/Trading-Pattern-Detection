import logging
import os
import time
import pandas as pd
import numpy as np
from ibapi.contract import Contract

logger = logging.getLogger(__name__)

# --- Configuration --- #
MIN_MARKET_CAP = float(os.getenv('SCREENER_MIN_MARKET_CAP', 1000000000))
MIN_AVG_VOLUME = int(os.getenv('SCREENER_MIN_AVG_VOLUME', 1000000))
MIN_PRICE = float(os.getenv('SCREENER_MIN_PRICE', 10))
MAX_PRICE = float(os.getenv('SCREENER_MAX_PRICE', 1000))
MIN_VOLATILITY = float(os.getenv('SCREENER_MIN_VOLATILITY', 0.02))
MAX_STOCKS_TO_MONITOR = int(os.getenv('SCREENER_MAX_STOCKS_TO_MONITOR', 25))

# --- Symbol Source (Placeholder) --- #
def get_potential_symbols():
    """ Returns a list of symbols to screen. 
        Placeholder: Returns a hardcoded list. 
        A real implementation might fetch from an API, file, or scan results.
    """
    # Example list - replace with a more dynamic source if needed
    return [
        "AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "META", "TSLA", "BRK.B", "LLY", "JPM",
        "V", "XOM", "UNH", "JNJ", "MA", "PG", "AVGO", "ORCL", "HD", "CVX", "MRK",
        "COST", "ABBV", "PEP", "ADBE", "CSCO", "BAC", "MCD", "TMO", "WMT", "CRM",
        "KO", "NFLX", "AMD", "INTC", "DIS", "VZ", "QCOM", "IBM", "GS", "MMM",
        "CAT", "BA", "HON", "RTX", "GE", "F", "GM", "UBER", "PYPL", "SQ",
        "PLTR", "AI", "COIN", "SOFI", "RIVN", "LCID", "NIO", "SNAP", "RBLX", "U"
        # Add more symbols as needed
    ]

# --- Contract Creation --- #
def create_stock_contract(symbol, exchange="SMART", currency="USD"):
    """ Helper function to create a stock contract. """
    contract = Contract()
    contract.symbol = symbol
    contract.secType = "STK"
    contract.exchange = exchange
    contract.currency = currency
    # Specify primary exchange for US stocks if needed
    # contract.primaryExchange = "NASDAQ" # or "NYSE", "ARCA"
    return contract

# --- Metrics Calculation --- #
def calculate_stock_metrics(symbol, ib_app):
    """ 
    Calculates screening metrics for a single stock symbol using historical data.
    Fetches 1 month of daily data to calculate avg volume, volatility, and price.
    
    Args:
        symbol (str): The stock symbol.
        ib_app (IBKRApp): The connected IBKR application instance.

    Returns:
        dict: A dictionary containing metrics ('symbol', 'avg_volume', 
              'volatility', 'last_price', 'market_cap_est') or None if data fails.
    """
    logger.debug(f"Calculating metrics for {symbol}...")
    contract = create_stock_contract(symbol)
    req_id = ib_app.get_next_request_id()
    if not req_id:
        logger.error(f"Could not get request ID for metrics calculation ({symbol}).")
        return None

    # Request 1 month of daily data
    endDateTime = ""
    durationStr = "1 M"
    barSizeSetting = "1 day"
    whatToShow = "TRADES"
    useRTH = 1
    formatDate = 1
    keepUpToDate = False

    # Clear any previous data for this req_id if reusing IBKRApp instance across calls
    if req_id in ib_app.historical_data_store:
         del ib_app.historical_data_store[req_id]
    ib_app.historical_data_store[req_id] = [] # Initialize storage

    ib_app.reqHistoricalData(
        req_id, contract, endDateTime, durationStr, barSizeSetting,
        whatToShow, useRTH, formatDate, keepUpToDate, []
    )

    # Wait for data to arrive
    if not ib_app.wait_for_request_completion(req_id, timeout=30):
        logger.warning(f"Timeout or error fetching historical data for metrics ({symbol}).")
        # Clean up partial data if any
        if req_id in ib_app.historical_data_store:
            del ib_app.historical_data_store[req_id]
        return None

    # Process the received data
    bars = ib_app.historical_data_store.get(req_id, [])
    # Clean up stored data after processing
    if req_id in ib_app.historical_data_store:
         del ib_app.historical_data_store[req_id]

    if not bars:
        logger.warning(f"No historical data returned for metrics ({symbol}).")
        return None

    try:
        # Convert to Pandas DataFrame for easier calculation
        df = pd.DataFrame([{ 
            'date': pd.to_datetime(b.date), # Convert date string to datetime
            'open': b.open, 
            'high': b.high, 
            'low': b.low, 
            'close': b.close, 
            'volume': b.volume 
        } for b in bars])
        df.set_index('date', inplace=True)

        if df.empty or len(df) < 2: # Need at least 2 data points for volatility
             logger.warning(f"Insufficient data points ({len(df)}) for metrics calculation ({symbol}).")
             return None

        avg_volume = df['volume'].mean()
        # Calculate daily log returns for volatility
        df['log_return'] = np.log(df['close'] / df['close'].shift(1))
        # Daily volatility (standard deviation of log returns)
        volatility = df['log_return'].std()
        # Annualized volatility (optional): volatility * np.sqrt(252)
        
        last_price = df['close'].iloc[-1]
        
        # Very rough market cap estimate (Price * Avg Volume) - Needs Shares Outstanding for accuracy
        market_cap_est = last_price * avg_volume 

        metrics = {
            'symbol': symbol,
            'avg_volume': int(avg_volume),
            'volatility': volatility,
            'last_price': last_price,
            'market_cap_est': market_cap_est # Note: This is NOT a true market cap
        }
        logger.debug(f"Metrics calculated for {symbol}: {metrics}")
        return metrics

    except Exception as e:
        logger.error(f"Error calculating metrics for {symbol}: {e}", exc_info=True)
        return None

# --- Screening Logic --- #
def start_stock_screener(ib_app):
    """ 
    Performs the stock screening process:
    1. Gets potential symbols.
    2. Calculates metrics for each symbol.
    3. Filters symbols based on criteria.
    4. Scores and ranks the filtered symbols.
    5. Returns the top N symbols.

    Args:
        ib_app (IBKRApp): The connected IBKR application instance.

    Returns:
        list: A list of the top stock symbols that passed the screen.
    """
    logger.info("Starting stock screener...")
    potential_symbols = get_potential_symbols()
    logger.info(f"Found {len(potential_symbols)} potential symbols to screen.")

    screened_stocks = []
    processed_count = 0
    for symbol in potential_symbols:
        metrics = calculate_stock_metrics(symbol, ib_app)
        processed_count += 1
        if metrics:
            # Apply filtering criteria
            passes_filter = (
                metrics['market_cap_est'] >= MIN_MARKET_CAP and
                metrics['avg_volume'] >= MIN_AVG_VOLUME and
                metrics['last_price'] >= MIN_PRICE and
                metrics['last_price'] <= MAX_PRICE and
                metrics['volatility'] >= MIN_VOLATILITY
            )
            
            if passes_filter:
                logger.info(f"Symbol {symbol} passed screening criteria.")
                # Score the stock (e.g., based on volatility and volume)
                # Simple scoring: higher volatility and volume = higher score
                score = (metrics['volatility'] * 100) + (metrics['avg_volume'] / 1000000) 
                screened_stocks.append({'symbol': symbol, 'score': score, 'metrics': metrics})
            else:
                 logger.debug(f"Symbol {symbol} did NOT pass screening criteria.")
        else:
             logger.warning(f"Could not calculate metrics for {symbol}. Skipping.")
        
        # Add a small delay to avoid request pacing issues if screening many symbols
        time.sleep(0.5) 
        logger.info(f"Screening progress: {processed_count}/{len(potential_symbols)}")

    # Sort stocks by score (descending)
    screened_stocks.sort(key=lambda x: x['score'], reverse=True)

    # Get the top N stocks
    top_stocks = [stock['symbol'] for stock in screened_stocks[:MAX_STOCKS_TO_MONITOR]]
    
    logger.info(f"Screening complete. Found {len(screened_stocks)} stocks passing criteria.")
    logger.info(f"Top {len(top_stocks)} stocks selected for monitoring: {top_stocks}")
    
    return top_stocks 