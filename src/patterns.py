import logging
import pandas as pd

logger = logging.getLogger(__name__)

def detect_h_pattern(candles):
    """
    Detects a simplified "h pattern" based on recent candles.
    The original JS description was minimal ("shaped like lowercase h").
    This implementation looks for:
    - A recent high (top of the h)
    - A pullback (downstroke of the h)
    - A lower high / consolidation (right side of the h)
    - Potentially breaking below the low of the pullback.
    
    Args:
        candles (pd.DataFrame): DataFrame of candles with columns 
                                ['open', 'high', 'low', 'close']. 
                                Index should be datetime.
                                Assumes data is sorted chronologically.
                                Needs at least 4 candles.

    Returns:
        bool: True if the pattern is detected in the last few candles, False otherwise.
    """
    if candles is None or len(candles) < 4:
        return False

    try:
        # Look at the last 4 candles for simplicity
        last_4 = candles.iloc[-4:]
        
        c4 = last_4.iloc[-1] # Current candle
        c3 = last_4.iloc[-2] # Previous candle
        c2 = last_4.iloc[-3] # Candle before previous
        c1 = last_4.iloc[-4] # First candle in sequence

        # Rough conditions for an "h" shape ending at c4:
        # 1. c1 or c2 made a recent high
        recent_high = max(c1['high'], c2['high'])
        # 2. c2 or c3 pulled back from the high
        pullback_low = min(c2['low'], c3['low'])
        # 3. c3 or c4 made a lower high than recent_high
        lower_high = max(c3['high'], c4['high'])
        # 4. c4 is closing near or below the pullback low
        
        # Conditions:
        is_h_pattern = (
            lower_high < recent_high and  # Lower high formed
            c4['close'] < c3['high'] and # Current close below the lower high's peak
            c4['close'] <= pullback_low + (recent_high - pullback_low) * 0.1 # Closing near or below pullback low (added tolerance)
            # More robust checks could involve candle body sizes, ranges etc.
        )
        
        if is_h_pattern:
             logger.debug("Potential h-pattern detected ending at %s", c4.name)
             return True
        else:
             return False
             
    except Exception as e:
        logger.error(f"Error detecting h-pattern: {e}", exc_info=True)
        return False


def detect_30_min_pivot(candles):
    """
    Detects a 30-minute pivot pattern based on the description:
    "Two inside 30-minute candles followed by a high volume break in either direction"

    Args:
        candles (pd.DataFrame): DataFrame of 30-minute candles with columns 
                                ['open', 'high', 'low', 'close', 'volume'].
                                Index should be datetime.
                                Assumes data is sorted chronologically.
                                Needs at least 3 candles.

    Returns:
        str or None: "break_up", "break_down" if pattern detected, None otherwise.
    """
    if candles is None or len(candles) < 3:
        return None
        
    try:
        # Look at the last 3 candles
        c3 = candles.iloc[-1] # Breakout candle
        c2 = candles.iloc[-2] # Second inside candle
        c1 = candles.iloc[-3] # First inside candle (relative to c0)
        c0 = candles.iloc[-4] # The candle defining the range for the inside candles

        # Check for two inside candles (c1 and c2 inside c0's range)
        is_c1_inside = c1['high'] < c0['high'] and c1['low'] > c0['low']
        is_c2_inside = c2['high'] < c0['high'] and c2['low'] > c0['low']
        
        if not (is_c1_inside and is_c2_inside):
            # logger.debug("Last two candles are not inside candles relative to candle -4.")
            return None # Not the setup we are looking for

        # Check for high volume breakout candle (c3)
        # Define "high volume" - e.g., > 1.5x the average of the previous N candles
        # Let's use average of previous 10 candles available (or fewer if less data)
        avg_volume_lookback = min(10, len(candles) - 1)
        avg_volume = candles['volume'].iloc[-(avg_volume_lookback + 1):-1].mean()
        is_high_volume = c3['volume'] > (avg_volume * 1.5) # Threshold adjustable
        
        if not is_high_volume:
            # logger.debug("Breakout candle volume is not high enough.")
            return None

        # Check for breakout direction
        break_up = c3['close'] > c0['high']
        break_down = c3['close'] < c0['low']

        if break_up:
            logger.debug("30-min pivot break UP detected ending at %s", c3.name)
            return "break_up"
        elif break_down:
            logger.debug("30-min pivot break DOWN detected ending at %s", c3.name)
            return "break_down"
        else:
            # logger.debug("High volume candle did not break the range.")
            return None
            
    except Exception as e:
        logger.error(f"Error detecting 30-min pivot: {e}", exc_info=True)
        return None 