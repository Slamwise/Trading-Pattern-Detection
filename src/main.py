import logging
import time
import threading
import datetime
import os
import pandas as pd
import pytz
import sqlite3
from tabulate import tabulate

from dotenv import load_dotenv
from ibapi.client import EClient
from ibapi.wrapper import EWrapper
from ibapi.contract import Contract
# from ibapi.order import Order # Removed as not used for historical data focus
from ibapi.ticktype import TickTypeEnum # Still useful for some error/info messages
from ibapi.common import BarData # For historical data

# Import local modules
import screener
import patterns

# --- Configuration & Logging Setup ---
load_dotenv() # Load environment variables from .env file

log_level = os.getenv('LOG_LEVEL', 'INFO').upper()
log_file = os.getenv('LOG_FILE')

logging.basicConfig(
    level=log_level,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=([
        logging.FileHandler(log_file),
        logging.StreamHandler() # Also log to console
    ] if log_file else [logging.StreamHandler()])
)

logger = logging.getLogger(__name__)

# --- IBKR Application Class ---
class IBKRApp(EWrapper, EClient):
    """ Interactive Brokers API Application Class """
    def __init__(self):
        EClient.__init__(self, self)
        self.nextOrderId = None
        self.connected_event = threading.Event()
        self.request_events = {}
        # Dictionary to store historical data by request ID
        self.historical_data_store = {}  # {req_id: [bar1, bar2, ...]}

    def nextValidId(self, orderId: int):
        """ Receives the next valid order id after connection. """
        super().nextValidId(orderId)
        self.nextOrderId = orderId
        logger.info(f"Connection successful. Next Valid Order ID: {orderId}")
        # Signal that connection is established and we have a valid order ID
        self.connected_event.set()

    def get_next_request_id(self):
        """ Safely gets the next available request ID. """
        if self.nextOrderId is None:
            logger.error("Cannot get next request ID, not connected or nextValidId not received yet.")
            return None
        req_id = self.nextOrderId
        self.nextOrderId += 1
        # Create an event for this request ID
        self.request_events[req_id] = threading.Event()
        return req_id

    def wait_for_request_completion(self, req_id, timeout=30): # Increased timeout for potentially larger historical requests
        """ Waits for a specific request ID's event to be set. """
        if req_id not in self.request_events:
            logger.warning(f"Request ID {req_id} not found for waiting.")
            return False
        logger.debug(f"Waiting for completion of request ID: {req_id} (Timeout: {timeout}s)")
        completed = self.request_events[req_id].wait(timeout)
        if not completed:
            logger.warning(f"Timeout waiting for request ID: {req_id}")
        else:
            logger.debug(f"Request ID {req_id} completed.")
        # Clean up the event
        if req_id in self.request_events:
             del self.request_events[req_id]
        return completed

    def signal_request_completion(self, req_id):
        """ Signals that a request associated with req_id is complete. """
        if req_id in self.request_events:
            self.request_events[req_id].set()
        else:
            # This can happen if the request finishes after the timeout or was never waited for
            logger.debug(f"Received completion signal for untracked/timed-out request ID: {req_id}")

    # --- Error Handling ---
    def error(self, reqId, errorCode, errorString, advancedOrderRejectJson=""):
        """ Handles errors reported by TWS/Gateway. """
        # It's often useful to call the superclass method if overridden
        # super().error(reqId, errorCode, errorString, advancedOrderRejectJson)

        # Ignore informational messages (like connection status)
        # See: https://interactivebrokers.github.io/tws-api/message_codes.html
        if errorCode in [2104, 2106, 2108, 2158, 2103, 2105, 2107, 2119, 2157, 2168, 2169]:
            logger.info(f"IB Info ({errorCode}): {errorString} (ReqId: {reqId})")
        elif errorCode == 2150: # Invalid account code
             logger.error(f"IB Error ({errorCode}): {errorString} - Invalid Account Code specified? (ReqId: {reqId})")
        # Handle the connection failure specifically
        elif errorCode == 502: # Couldn't connect to TWS/Gateway
            logger.error(f"IB Error ({errorCode}): {errorString} - Could not connect. Is TWS/Gateway running and configured? (ReqId: {reqId})")
            # Optionally signal completion for requests waiting on connection? Or handle globally.
            if reqId is not None and reqId > 0:
                 self.signal_request_completion(reqId) # Unblock any waiting request
            # Potentially try to stop the app or signal failure globally
            self.connected_event.set() # Allow the main thread to potentially exit if waiting
        elif errorCode == 10089: # Market data subscription error (Less relevant now, but keep handler)
            logger.error(f"IB Error ({errorCode}): {errorString} - Missing API market data subscription? (ReqId: {reqId})")
            # Signal completion for this request so the app doesn't hang waiting for it
            if reqId is not None and reqId > 0:
                 self.signal_request_completion(reqId)
        elif errorCode == 162: # Historical market data Service error message
             logger.error(f"IB Error ({errorCode}): {errorString} - Historical data query error. Check parameters. (ReqId: {reqId})")
             if reqId is not None and reqId > 0:
                 self.signal_request_completion(reqId)
        elif errorCode == 321: # Error validating request:- TWS needs to be restarted...
             logger.error(f"IB Error ({errorCode}): {errorString} - TWS needs restart? (ReqId: {reqId})")
             if reqId is not None and reqId > 0:
                 self.signal_request_completion(reqId)
        else:
            logger.error(f"IB Error ({errorCode}): {errorString} (ReqId: {reqId}, AdvancedRejectInfo: {advancedOrderRejectJson})")
            # If an error occurs for a specific request, signal its 'completion' to unblock waits
            if reqId is not None and reqId > 0: # reqId can be -1 or None for general messages
                 self.signal_request_completion(reqId)

    # --- Historical Data Callbacks ---
    def historicalData(self, reqId: int, bar: BarData):
        """ Handles incoming historical data bars. """
        # Store the bar in our data store
        if reqId not in self.historical_data_store:
            self.historical_data_store[reqId] = []
        self.historical_data_store[reqId].append(bar)
        
        # Log only occasionally to avoid flooding console
        if len(self.historical_data_store[reqId]) % 10 == 0 or len(self.historical_data_store[reqId]) == 1:
            logger.debug(f"Historical Bar [{len(self.historical_data_store[reqId])}] - ReqId: {reqId}, Time: {bar.date}, O: {bar.open}, H: {bar.high}, L: {bar.low}, C: {bar.close}, V: {bar.volume}")

    def historicalDataEnd(self, reqId: int, start: str, end: str):
        """ Indicates the end of a historical data request. """
        super().historicalDataEnd(reqId, start, end)
        logger.info(f"Historical Data End - ReqId: {reqId}, Start: {start}, End: {end}, Bars: {len(self.historical_data_store.get(reqId, []))}")
        # Signal completion for this request
        self.signal_request_completion(reqId)

    # --- Head Timestamp Callback ---
    def headTimestamp(self, reqId: int, headTimestamp: str):
        """ Receives the earliest available data point timestamp. """
        super().headTimestamp(reqId, headTimestamp)
        logger.info(f"Head Timestamp - ReqId: {reqId}, Timestamp: {headTimestamp}")
        # Potentially convert to datetime if format is known (e.g., epoch)
        try:
            # Try converting as YYYYMMDD hh:mm:ss format first (Format 1)
            if ' ' in headTimestamp:
                 dt_object = datetime.datetime.strptime(headTimestamp.split(' ')[0], '%Y%m%d') # Just get date part
            else:
                 # Try converting as integer epoch timestamp (Format 2)
                 dt_object = datetime.datetime.fromtimestamp(int(headTimestamp))
            logger.info(f"Head Timestamp (parsed date/datetime): {dt_object}")
        except ValueError as e:
            logger.warning(f"Could not parse head timestamp '{headTimestamp}': {e}")
        # Signal completion for this request
        self.signal_request_completion(reqId)

    # --- Connection Handling ---
    def run_loop(self):
        """ Runs the EClient message loop. """
        logger.info("Starting IBKR message loop.")
        self.run()
        logger.info("IBKR message loop finished.")

    def stop(self):
        """ Disconnects from TWS/Gateway. """
        logger.info("Disconnecting from IBKR...")
        # Add a small delay before disconnect sometimes helps clean closure
        time.sleep(0.5)
        self.disconnect()
        logger.info("Disconnected.")

# --- Helper Function to Create Contract ---
def create_stock_contract(symbol="AAPL", exchange="SMART", currency="USD"):
    """ Helper function to create a simple stock contract. """
    contract = Contract()
    contract.symbol = symbol
    contract.secType = "STK"
    contract.exchange = exchange
    contract.currency = currency
    # For US stocks, you might want to specify the primary exchange for routing
    # contract.primaryExchange = "NASDAQ" # or NYSE, ARCA, etc.
    return contract

# --- Helper Function to Convert BarData to DataFrame ---
def bars_to_dataframe(bars):
    """
    Convert a list of BarData objects to pandas DataFrame.
    
    Args:
        bars (list): List of BarData objects.
    
    Returns:
        pd.DataFrame: DataFrame with columns open, high, low, close, volume.
                      Index is the parsed date.
    """
    if not bars:
        return None
    
    try:
        # Convert BarData objects to dict format for pandas
        df = pd.DataFrame([{
            'date': parse_bar_date(bar.date),
            'open': bar.open,
            'high': bar.high,
            'low': bar.low,
            'close': bar.close,
            'volume': bar.volume
        } for bar in bars])
        
        # Set the date as index
        df.set_index('date', inplace=True)
        
        # Sort by date (should already be sorted, but just in case)
        df.sort_index(inplace=True)
        
        return df
    except Exception as e:
        logger.error(f"Error converting bars to DataFrame: {e}", exc_info=True)
        return None

def parse_bar_date(date_str):
    """
    Parse date string from IB API into pandas datetime.
    Handles various formats including timezone information.
    
    Args:
        date_str (str): Date string from IB API
    
    Returns:
        pd.Timestamp: Parsed datetime
    """
    try:
        if ' ' not in date_str:
            # Unix timestamp format
            return pd.to_datetime(int(date_str), unit='s')
            
        # Check if date contains timezone information
        if 'US/Eastern' in date_str or 'GMT' in date_str or any(tz in date_str for tz in pytz.all_timezones):
            # Extract the date and time part without timezone
            date_parts = date_str.split(' ')
            date_part = date_parts[0]
            time_part = date_parts[1] if len(date_parts) > 1 else "00:00:00"
            
            # Format: YYYYMMDD HH:MM:SS
            datetime_str = f"{date_part[:4]}-{date_part[4:6]}-{date_part[6:8]} {time_part}"
            dt = pd.to_datetime(datetime_str)
            
            # Handle timezone if present (but we've already extracted the datetime part)
            # This allows us to work with the parsed date even if we can't fully handle the timezone
            return dt
        else:
            # Try standard pandas parsing for simpler formats
            return pd.to_datetime(date_str)
    except Exception as e:
        logger.warning(f"Error parsing date '{date_str}': {e}")
        # Fallback to parsing just the date portion if possible
        try:
            if len(date_str) >= 8:
                date_part = date_str[:8]
                return pd.to_datetime(f"{date_part[:4]}-{date_part[4:6]}-{date_part[6:8]}")
        except:
            pass
        # If all else fails, return current time as a last resort
        logger.error(f"Could not parse date string: {date_str}")
        return pd.Timestamp.now()

# --- Database Functionality --- #
def initialize_database():
    """
    Initialize SQLite database and create tables if they don't exist.
    
    Returns:
        sqlite3.Connection: Database connection object
    """
    db_path = os.getenv("DB_PATH", "trading_patterns.db")
    logger.info(f"Initializing database at {db_path}")
    
    conn = sqlite3.connect(db_path)
    
    # Create pattern_results table if it doesn't exist
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS pattern_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT NOT NULL,
            date TEXT NOT NULL,
            pattern_type TEXT NOT NULL,
            timeframe TEXT,
            status TEXT NOT NULL,
            notes TEXT,
            created_at TEXT NOT NULL
        )
    ''')
    # Remove old columns if they exist (optional, handle carefully)
    # try:
    #     cursor.execute('ALTER TABLE pattern_results DROP COLUMN h_pattern')
    #     cursor.execute('ALTER TABLE pattern_results DROP COLUMN pivot_pattern')
    # except sqlite3.OperationalError:
    #     pass # Ignore if columns don't exist
            
    conn.commit()
    
    return conn

def save_pattern_results(conn, results):
    """
    Save pattern detection results to database.
    
    Args:
        conn (sqlite3.Connection): Database connection
        results (list): List of dictionaries containing detected pattern results
    
    Returns:
        bool: True if successful, False otherwise
    """
    if not results: # Don't do anything if no patterns were detected
        logger.info("No detected patterns to save.")
        return True
        
    try:
        cursor = conn.cursor()
        for result in results:
            cursor.execute('''
                INSERT INTO pattern_results 
                (symbol, date, pattern_type, timeframe, status, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (
                result['symbol'],
                result['date'],
                result['pattern_type'], 
                result.get('timeframe'), # Use get() in case timeframe is missing (e.g. for errors)
                result['status'],
                result.get('notes', ''),
                datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            ))
        
        conn.commit()
        logger.info(f"Saved {len(results)} detected pattern results to database")
        return True
    except Exception as e:
        logger.error(f"Error saving pattern results to database: {e}", exc_info=True)
        return False

def display_pattern_summary(results):
    """
    Display a summary of detected pattern results.
    
    Args:
        results (list): List of dictionaries containing detected pattern results
                        (each dict has 'symbol', 'pattern_type', 'timeframe', 'status').
    """
    if not results:
        logger.info("No patterns detected to display")
        return
    
    # Prepare data for tabulate
    table_data = []
    for result in results:
        # Example entry: ["AAPL", "h_pattern", "15 mins", "Detected"]
        # Example entry: ["MSFT", "30min_pivot", "30 mins", "Detected (break_up)"]
        table_data.append([
            result.get('symbol', 'N/A'),
            result.get('pattern_type', 'N/A'),
            result.get('timeframe', 'N/A'), # Timeframe might be None/missing for errors
            result.get('status', 'N/A')
        ])
    
    # Display summary table
    headers = ["Symbol", "Pattern Type", "Timeframe", "Status"]
    try:
        table = tabulate(table_data, headers=headers, tablefmt="grid")
        logger.info("\n--- Detected Pattern Summary ---\n" + table)
    except ImportError:
        logger.warning("Tabulate library not found. Displaying basic list instead.")
        logger.info("\n--- Detected Pattern Summary ---")
        for row in table_data:
            logger.info(f"- Symbol: {row[0]}, Pattern: {row[1]}, Timeframe: {row[2]}, Status: {row[3]}")
    except Exception as e:
        logger.error(f"Error displaying pattern summary table: {e}")
        # Fallback to basic logging
        logger.info("\n--- Detected Pattern Summary (Fallback) ---")
        for result in results:
            logger.info(str(result))

# --- Helper Function to Request Historical Data ---
def request_historical_data_for_pattern(app, symbol, pattern_type, barSize="30 mins", duration="2 D"):
    """
    Requests historical data appropriate for a specific pattern detection.
    
    Args:
        app (IBKRApp): The connected IBKR application instance.
        symbol (str): The stock symbol.
        pattern_type (str): "h_pattern" or "30min_pivot"
        barSize (str): The bar size for the historical data (e.g., "1 min", "30 mins", "1 day").
        duration (str): The duration string (e.g., "1 D", "2 W").
    
    Returns:
        tuple: (req_id, df) - The request ID and resulting DataFrame, or (None, None) on failure.
    """
    contract = create_stock_contract(symbol)
    req_id = app.get_next_request_id()
    if not req_id:
        logger.error(f"Could not get request ID for {pattern_type} data request ({symbol}).")
        return None, None
    
    # Initialize storage for this request
    if req_id in app.historical_data_store:
        del app.historical_data_store[req_id]
    app.historical_data_store[req_id] = []
    
    # Configure request parameters based on pattern type
    # barSize and duration are now passed as arguments
    # if pattern_type == "h_pattern":
    #     # For h-pattern, 30-minute or 1-hour data for a longer period
    #     barSize = "30 mins" # Removed
    #     duration = "2 D"  # 2 days # Removed
    # elif pattern_type == "30min_pivot":
    #     # For 30-min pivot pattern, 30-minute data for enough bars to see inside pattern
    #     # Keeping 30 mins as default for pivot, but allow override if needed later
    #     # barSize = "30 mins" # Use default or passed value
    #     duration = "1 D"  # 1 day # Use passed value
    # else:
    #     logger.error(f"Unknown pattern type: {pattern_type}") # This check might be redundant now
    #     return None, None
    
    # Common parameters
    endDateTime = ""  # now
    whatToShow = "TRADES"
    useRTH = 1  # Regular Trading Hours
    formatDate = 1  # Readable dates
    keepUpToDate = False  # Historical only, not live updates
    
    logger.info(f"Requesting {duration} of {barSize} bars for {symbol} for {pattern_type}... Req ID: {req_id}")
    app.reqHistoricalData(
        req_id,
        contract,
        endDateTime,
        duration,
        barSize,
        whatToShow,
        useRTH,
        formatDate,
        keepUpToDate,
        []
    )
    
    # Wait for data
    if not app.wait_for_request_completion(req_id, timeout=30):
        logger.warning(f"Timeout waiting for historical data request ({symbol}, {pattern_type}).")
        if req_id in app.historical_data_store:
            logger.warning(f"Request timed out but received {len(app.historical_data_store[req_id])} bars.")
            # We'll continue with partial data
        else:
            return None, None
    
    # Convert data to DataFrame
    bars = app.historical_data_store.get(req_id, [])
    df = bars_to_dataframe(bars)
    
    # Don't delete data here, leave it for the caller to clean up
    
    return req_id, df

# --- Main Execution --- #
if __name__ == "__main__":
    logger.info("Starting Trading Pattern Detection Application...")
    
    # Define timeframes to check for H-patterns
    # TODO: Potentially move to config or command-line args
    H_PATTERN_TIMEFRAMES = ["5 mins", "15 mins", "30 mins", "1 hour"] 
    # Define default duration for H-patterns (can be adjusted per timeframe if needed)
    H_PATTERN_DURATION = "2 D" 
    # Define fixed timeframe and duration for 30-min pivot
    PIVOT_TIMEFRAME = "30 mins"
    PIVOT_DURATION = "1 D"

    # Initialize IBKR connection
    app = IBKRApp()
    
    ib_host = os.getenv("IB_HOST", "127.0.0.1")
    ib_port = int(os.getenv("IB_PORT", 7496))
    ib_client_id = int(os.getenv("IB_CLIENT_ID", 1))
    
    logger.info(f"Connecting to IBKR at {ib_host}:{ib_port} with Client ID {ib_client_id}")
    app.connect(ib_host, ib_port, ib_client_id)
    
    # Start the message processing loop in a separate thread
    api_thread = threading.Thread(target=app.run_loop, daemon=True)
    api_thread.start()
    
    # Wait for connection
    if not app.connected_event.wait(timeout=10):
        logger.error("Failed to connect or receive nextValidId within timeout.")
        try:
            app.stop()
        except Exception as e:
            logger.error(f"Exception during stop on connection failure: {e}")
        exit(1)
    
    # Initialize database
    db_conn = initialize_database()
    
    # List to store pattern detection results
    # Each item will represent a DETECTED pattern
    pattern_results = [] 
    
    # --- Run Stock Screener --- #
    logger.info("--- Running Stock Screener to Find Target Symbols ---")
    try:
        target_symbols = screener.start_stock_screener(app)
        if not target_symbols:
            logger.warning("No symbols passed the screening process. Using default example list.")
            target_symbols = ["AAPL", "MSFT", "AMZN", "GOOGL", "TSLA"]
    except Exception as e:
        logger.error(f"Error during stock screening: {e}", exc_info=True)
        logger.warning("Using default example symbols after screening error.")
        target_symbols = ["AAPL", "MSFT", "AMZN", "GOOGL", "TSLA"]
    
    # --- Check Patterns for Each Target Symbol --- #
    logger.info(f"--- Checking Trading Patterns for {len(target_symbols)} Symbols ---")
    
    for symbol in target_symbols:
        logger.info(f"Analyzing patterns for {symbol}...")
        
        # --- Check for H-Pattern across multiple timeframes --- #
        h_pattern_found_on_any_tf = False
        for tf in H_PATTERN_TIMEFRAMES:
            logger.info(f"Checking H-Pattern for {symbol} on {tf} timeframe...")
            
            # Request data for this specific timeframe
            req_id, h_pattern_data = request_historical_data_for_pattern(
                app, symbol, "h_pattern", barSize=tf, duration=H_PATTERN_DURATION
            )
            
            if h_pattern_data is not None and not h_pattern_data.empty:
                # Check for h-pattern
                h_pattern_detected = patterns.detect_h_pattern(h_pattern_data)
                
                if h_pattern_detected:
                    logger.info(f"!!! H-PATTERN DETECTED for {symbol} on {tf} timeframe !!!")
                    h_pattern_found_on_any_tf = True
                    # Append a specific result for this detection
                    pattern_results.append({
                        'symbol': symbol,
                        'date': datetime.datetime.now().strftime('%Y-%m-%d'),
                        'pattern_type': 'h_pattern',
                        'timeframe': tf, 
                        'status': 'Detected', # Explicit status
                        'notes': f"H-pattern detected on {tf}."
                    })
                # else:
                    # No need to log absence for every timeframe unless verbose=True?
                    # logger.info(f"No h-pattern detected for {symbol} on {tf}")
                
                # Clean up data for this request
                if req_id in app.historical_data_store:
                    del app.historical_data_store[req_id]
            else:
                logger.warning(f"Could not retrieve or process h-pattern data for {symbol} on {tf}.")
                # Optionally log failed attempts if needed
                # pattern_results.append({
                #     'symbol': symbol, 'date': datetime.datetime.now().strftime('%Y-%m-%d'),
                #     'pattern_type': 'h_pattern', 'timeframe': tf, 'status': 'Data Error',
                #     'notes': f"Failed to get data for {tf}."
                # })

            # Small pause between timeframe requests for the same symbol
            time.sleep(0.5) # Shorter pause than between symbols

        if not h_pattern_found_on_any_tf:
             logger.info(f"No h-pattern detected for {symbol} on any checked timeframe.")

        # --- Check for 30-Minute Pivot Pattern --- #
        logger.info(f"Checking 30min Pivot Pattern for {symbol}...")
        req_id, pivot_pattern_data = request_historical_data_for_pattern(
            app, symbol, "30min_pivot", barSize=PIVOT_TIMEFRAME, duration=PIVOT_DURATION
        )
        
        if pivot_pattern_data is not None and not pivot_pattern_data.empty:
            # Check for 30-min pivot
            pivot_result = patterns.detect_30_min_pivot(pivot_pattern_data)
            
            if pivot_result and pivot_result != 'none': # Assuming 'none' or None means not detected
                pivot_status = f"Detected ({pivot_result})" # e.g., Detected (break_up)
                logger.info(f"!!! 30-MINUTE PIVOT ({pivot_result.upper()}) DETECTED for {symbol} !!!")
                pattern_results.append({
                    'symbol': symbol,
                    'date': datetime.datetime.now().strftime('%Y-%m-%d'),
                    'pattern_type': '30min_pivot',
                    'timeframe': PIVOT_TIMEFRAME, # Store the timeframe used
                    'status': pivot_status,
                    'notes': f"30-min pivot ({pivot_result}) detected."
                })
            else:
                 logger.info(f"No 30-minute pivot detected for {symbol}")
            
            # Clean up data for this request
            if req_id in app.historical_data_store:
                del app.historical_data_store[req_id]
        else:
            logger.warning(f"Could not retrieve or process 30-min pivot data for {symbol}.")
            # Optionally log this failure
            # pattern_results.append({
            #     'symbol': symbol, 'date': datetime.datetime.now().strftime('%Y-%m-%d'),
            #     'pattern_type': '30min_pivot', 'timeframe': PIVOT_TIMEFRAME, 'status': 'Data Error',
            #     'notes': "Failed to get data for 30min pivot."
            # })
        
        # Small pause between symbols to manage request rate
        time.sleep(1)
    
    # --- Display Summary and Save to Database --- #
    display_pattern_summary(pattern_results)
    
    # Save results to database
    if pattern_results:
        save_pattern_results(db_conn, pattern_results)
    
    # Close database connection
    db_conn.close()
    
    # --- Cleanup and Exit --- #
    logger.info("All pattern detection complete.")
    app.stop()
    # Wait for the API thread to finish (with timeout to prevent hanging)
    api_thread.join(timeout=5)
    logger.info("Trading Pattern Detection Application finished.") 