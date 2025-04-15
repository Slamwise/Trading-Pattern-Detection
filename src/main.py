import logging
import time
import threading
import datetime
import os

from dotenv import load_dotenv
from ibapi.client import EClient
from ibapi.wrapper import EWrapper
from ibapi.contract import Contract
# from ibapi.order import Order # Removed as not used for historical data focus
from ibapi.ticktype import TickTypeEnum # Still useful for some error/info messages potentially
from ibapi.common import BarData # For historical data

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

    # --- Market Data Callbacks (Live/Streaming) - Removed ---
    # def tickPrice(...)
    # def tickSize(...)
    # def tickString(...)

    # --- Historical Data Callbacks ---
    def historicalData(self, reqId: int, bar: BarData):
        """ Handles incoming historical data bars. """
        # super().historicalData(reqId, bar) # Superclass method is empty
        # Log only first few bars per request to avoid flooding console
        # A proper implementation would store/process the bars
        logger.info(f"Historical Bar - ReqId: {reqId}, Time: {bar.date}, O: {bar.open}, H: {bar.high}, L: {bar.low}, C: {bar.close}, V: {bar.volume}")
        # TODO: Add logic to process/store historical bars (e.g., add to a list/DataFrame)

    def historicalDataEnd(self, reqId: int, start: str, end: str):
        """ Indicates the end of a historical data request. """
        super().historicalDataEnd(reqId, start, end)
        logger.info(f"Historical Data End - ReqId: {reqId}, Start: {start}, End: {end}")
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

# --- Main Execution --- #
if __name__ == "__main__":
    logger.info("Starting historical data application...")

    app = IBKRApp()

    ib_host = os.getenv("IB_HOST", "127.0.0.1")
    ib_port = int(os.getenv("IB_PORT", 7496))
    ib_client_id = int(os.getenv("IB_CLIENT_ID", 1))

    logger.info(f"Connecting to IBKR at {ib_host}:{ib_port} with Client ID {ib_client_id}")
    app.connect(ib_host, ib_port, ib_client_id)

    # Start the message processing loop in a separate thread
    api_thread = threading.Thread(target=app.run_loop, daemon=True)
    api_thread.start()

    # Wait for connection and nextValidId
    if not app.connected_event.wait(timeout=10): # Wait up to 10 seconds
        logger.error("Failed to connect or receive nextValidId within timeout.")
        # Attempt cleanup even on failure (though disconnect might not work if never connected)
        try:
            app.stop()
        except Exception as e:
             logger.error(f"Exception during stop on connection failure: {e}")
        exit(1)

    # --- Example Usage --- #

    # Create a contract object
    stock_contract = create_stock_contract("AAPL")

    # 1. Get Head Timestamp (Earliest available data)
    logger.info("--- Demonstrating Head Timestamp Request ---")
    head_req_id = app.get_next_request_id()
    if head_req_id:
        # Request format 1 (string YYYYMMDD hh:mm:ss TZ) - recommended for readability
        logger.info(f"Requesting head timestamp for {stock_contract.symbol} (Format 1)... Req ID: {head_req_id}")
        app.reqHeadTimeStamp(head_req_id, stock_contract, "TRADES", 0, 1) # useRTH=0 to get earliest overall
        app.wait_for_request_completion(head_req_id)
    else:
        logger.error("Could not get request ID for head timestamp.")

    # 2. Request Historical Data for Various Intervals
    logger.info("--- Demonstrating Historical Data Requests for Different Intervals ---")

    # Define intervals and corresponding durations
    # Bar Size Setting: 1 secs, 5 secs, 10 secs(v9.75+), 15 secs, 30 secs
    #                   1 min, 2 mins, 3 mins, 5 mins, 10 mins, 15 mins, 20 mins, 30 mins
    #                   1 hour, 2 hours, 3 hours, 4 hours, 8 hours
    #                   1 day, 1 week, 1 month
    intervals_to_test = {
        # Bar Size: Duration String
        "5 secs": "1800 S", # 30 minutes of 5-sec bars
        "1 min": "1 D",      # 1 day of 1-min bars
        "15 mins": "1 D",     # 1 day of 15-min bars
        "1 hour": "5 D",     # 5 days of 1-hour bars
        "1 day": "1 M",      # 1 month of daily bars
    }

    # Set common parameters
    endDateTime = "" # Empty string = use current time as end time
    whatToShow = "TRADES"
    useRTH = 1 # 1 = Only data within Regular Trading Hours, 0 = All data
    formatDate = 1 # 1 = yyyyMMdd{space}hh:mm:ss, 2 = epoch seconds
    keepUpToDate = False # Don't need streaming updates for historical data

    for bar_size, duration in intervals_to_test.items():
        hist_req_id = app.get_next_request_id()
        if not hist_req_id:
            logger.error(f"Could not get request ID for historical data ({bar_size}). Skipping.")
            continue

        logger.info(f"Requesting {duration} of {bar_size} bars for {stock_contract.symbol} ending '{endDateTime or 'now'}'... Req ID: {hist_req_id}")
        app.reqHistoricalData(
            hist_req_id,
            stock_contract,
            endDateTime,
            duration,
            bar_size,
            whatToShow,
            useRTH,
            formatDate,
            keepUpToDate,
            [] # Chart options (usually empty)
        )
        # Wait for historicalDataEnd callback for this specific request
        app.wait_for_request_completion(hist_req_id)
        logger.info(f"--- Finished request for {bar_size} bars ---")
        time.sleep(1) # Small pause between requests

    # --- Cleanup ---
    logger.info("All historical data requests complete. Stopping application...")
    app.stop()
    # Wait for the API thread to finish
    api_thread.join(timeout=5)
    logger.info("Application finished.") 