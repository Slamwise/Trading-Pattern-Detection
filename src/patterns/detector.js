const { getHistoricalData } = require('../api/ibkr');
const logger = require('../utils/logger');
const db = require('../utils/database');

/**
 * Set up pattern detectors for stock monitoring
 * @param {Object} ibkr - The IBKR client
 * @returns {Object} Pattern detector functions
 */
function setupPatternDetectors(ibkr) {
  // Store active monitoring jobs
  const monitoringJobs = new Map();
  
  // Initialize the SQLite database for candlestick storage
  db.initializeDatabase();
  
  // Store current candles being built for each symbol and timeframe
  const currentCandles = new Map();
  
  /**
   * Get an array of timeframes to check, from 15 minutes to 4 hours with 5-minute intervals where supported
   * @returns {Array} Array of timeframe objects with duration and barSize
   */
  function getTimeframes() {
    // IBKR API supports specific bar sizes
    // For minutes: 1, 2, 3, 5, 10, 15, 20, 30
    // For hours: 1, 2, 3, 4, 8
    const timeframes = [
      // Minute-based intervals
      { duration: '1 D', barSize: '15 mins' },
      { duration: '1 D', barSize: '20 mins' },
      { duration: '1 D', barSize: '30 mins' },
      // Hour-based intervals
      { duration: '2 D', barSize: '1 hour' },
      { duration: '3 D', barSize: '2 hours' },
      { duration: '5 D', barSize: '3 hours' },
      { duration: '5 D', barSize: '4 hours' },
    ];
    
    // Add 5-minute and 10-minute intervals for shorter timeframes
    if (process.env.INCLUDE_SHORT_INTERVALS === 'true') {
      timeframes.unshift(
        { duration: '1 D', barSize: '5 mins' },
        { duration: '1 D', barSize: '10 mins' }
      );
    }
    
    return timeframes;
  }
  
  /**
   * Initialize candlestick database for a symbol
   * @param {string} symbol - Stock symbol
   * @returns {Promise<void>}
   */
  async function initializeCandlestickData(symbol) {
    try {
      logger.info(`Initializing candlestick database for ${symbol}`);
      
      // Get all timeframes to monitor
      const timeframes = getTimeframes();
      
      // Initialize the map for current candles for this symbol
      if (!currentCandles.has(symbol)) {
        currentCandles.set(symbol, new Map());
      }
      
      const symbolCurrentCandles = currentCandles.get(symbol);
      
      // Load initial historical data for each timeframe
      for (const { duration, barSize } of timeframes) {
        logger.debug(`Loading historical ${barSize} data for ${symbol}`);
        
        // Get historical data from IBKR
        const candles = await getHistoricalData(ibkr, symbol, duration, barSize);
        
        if (candles.length > 0) {
          // Store in database
          db.saveCandlesticks(symbol, barSize, candles);
          logger.debug(`Loaded ${candles.length} ${barSize} candles for ${symbol}`);
          
          // Set up current candle for this timeframe
          const lastCandle = candles[candles.length - 1];
          
          // Get the timeframe in minutes
          let minutes;
          if (barSize.includes('mins')) {
            minutes = parseInt(barSize);
          } else if (barSize.includes('hour')) {
            minutes = parseInt(barSize) * 60;
          } else {
            minutes = 30; // Default fallback
          }
          
          // Calculate when the next candle should start
          const lastCandleTime = lastCandle.date;
          const candleInterval = minutes * 60 * 1000; // Convert to milliseconds
          const nextCandleTime = new Date(Math.ceil(lastCandleTime.getTime() / candleInterval) * candleInterval);
          
          // Initialize current candle for this timeframe
          symbolCurrentCandles.set(barSize, {
            date: nextCandleTime,
            open: lastCandle.close, // Initialize with last close
            high: lastCandle.close,
            low: lastCandle.close,
            close: lastCandle.close,
            volume: 0,
            minutesPeriod: minutes,
            lastUpdateTime: new Date()
          });
        } else {
          logger.warn(`No historical ${barSize} data available for ${symbol}`);
        }
      }
      
      // Set up real-time data subscription
      setupRealtimeDataSubscription(symbol);
      
    } catch (error) {
      logger.error(`Failed to initialize candlestick data for ${symbol}:`, error);
      throw error;
    }
  }
  
  /**
   * Set up subscription to real-time market data for a symbol
   * @param {string} symbol - Stock symbol
   */
  function setupRealtimeDataSubscription(symbol) {
    try {
      // Create a unique request ID for this subscription
      const reqId = Math.floor(Math.random() * 1000000);
      
      logger.info(`Setting up real-time data subscription for ${symbol}`);
      
      const symbolCurrentCandles = currentCandles.get(symbol);
      
      // Set up tick price handler
      ibkr.on('tickPrice', (tickerId, field, price) => {
        if (tickerId === reqId) {
          // Field 4 is last price
          if (field === 4) {
            updateCandles(symbol, price);
          }
        }
      });
      
      // Set up tick size handler for volume
      ibkr.on('tickSize', (tickerId, field, size) => {
        if (tickerId === reqId) {
          // Field 8 is volume
          if (field === 8) {
            // Update volume in candles
            for (const [barSize, candle] of symbolCurrentCandles.entries()) {
              candle.volumeTotal = size;
            }
          }
        }
      });
      
      // Function to update candles with new price data
      function updateCandles(symbol, price) {
        const now = new Date();
        
        // Update all timeframe candles
        for (const [barSize, candle] of symbolCurrentCandles.entries()) {
          // Calculate volume since last update (simple approximation)
          const timeSinceLastUpdate = now - candle.lastUpdateTime;
          const volumeIncrement = Math.max(1, Math.floor(timeSinceLastUpdate / 1000)); // 1 share per second as minimum
          candle.volume += volumeIncrement;
          
          // Update price data
          candle.high = Math.max(candle.high, price);
          candle.low = Math.min(candle.low, price);
          candle.close = price;
          candle.lastUpdateTime = now;
          
          // Check if candle is complete
          const candleEndTime = new Date(candle.date.getTime() + (candle.minutesPeriod * 60 * 1000));
          
          if (now >= candleEndTime) {
            // Add completed candle to history
            const completedCandle = {
              date: candle.date,
              open: candle.open,
              high: candle.high,
              low: candle.low,
              close: candle.close,
              volume: candle.volume
            };
            
            // Save candle to database
            db.saveCandlesticks(symbol, barSize, [completedCandle]);
            
            logger.debug(`Completed ${barSize} candle for ${symbol} - O:${completedCandle.open} H:${completedCandle.high} L:${completedCandle.low} C:${completedCandle.close} V:${completedCandle.volume}`);
            
            // Start a new candle
            const nextCandleTime = new Date(candle.date.getTime() + (candle.minutesPeriod * 60 * 1000));
            symbolCurrentCandles.set(barSize, {
              date: nextCandleTime,
              open: price,
              high: price,
              low: price,
              close: price,
              volume: 0,
              minutesPeriod: candle.minutesPeriod,
              lastUpdateTime: now
            });
          }
        }
      }
      
      // Request market data
      ibkr.reqMktData(
        reqId,
        {
          symbol,
          secType: 'STK',
          exchange: 'SMART',
          currency: 'USD',
        },
        '', // Generic tick list
        false, // Snapshot
        false // Regulatory snapshot
      );
      
      // Store the request ID for cleanup
      monitoringJobs.set(`${symbol}-marketdata`, reqId);
      
    } catch (error) {
      logger.error(`Failed to set up real-time data subscription for ${symbol}:`, error);
    }
  }
  
  /**
   * Detect h-pattern in candlestick data
   * @param {Array} candles - Array of candlestick data
   * @returns {boolean} True if h-pattern detected
   */
  function detectHPattern(candles) {
    // We need at least 5 candles to detect an h-pattern
    if (candles.length < 5) {
      return false;
    }
    
    // Get the last 5 candles
    const recentCandles = candles.slice(-5);
    
    // Check for h-pattern:
    // 1. First candle makes a high (left side of h)
    // 2. Second and third candles make lower highs (middle of h)
    // 3. Fourth candle makes a high similar to first (right side of h)
    // 4. Fifth candle starts breaking down (close < open)
    
    const [c1, c2, c3, c4, c5] = recentCandles;
    
    const leftSideHigh = c1.high;
    const middleLow1 = c2.high < leftSideHigh;
    const middleLow2 = c3.high < leftSideHigh;
    const rightSideHigh = c4.high >= (leftSideHigh * 0.95); // Within 5% of left side high
    const breakdown = c5.close < c5.open; // Bearish candle
    
    // Check the overall pattern shape
    return middleLow1 && middleLow2 && rightSideHigh && breakdown;
  }
  
  /**
   * Scan for local h-patterns
   * @param {string} symbol - Stock symbol
   * @returns {Object|null} h-pattern result or null
   */
  function scanLocalHPatterns(symbol) {
    try {
      const timeframes = getTimeframes();
      
      // Check each timeframe for h-patterns
      for (const { barSize } of timeframes) {
        // Get last 10 candles for this timeframe
        const endDate = new Date();
        const startDate = new Date(endDate.getTime() - (24 * 60 * 60 * 1000)); // 24 hours ago
        const candles = db.getCandlesticks(symbol, barSize, startDate, endDate);
        
        if (candles.length >= 5) {
          // Check for h-pattern in the most recent candles
          const result = detectHPattern(candles.slice(-10));
          
          if (result) {
            return {
              pattern: 'h-pattern',
              timeframe: barSize,
              candles: candles.slice(-5), // Include the last 5 candles
              barsAgo: result.barsAgo
            };
          }
        }
      }
      
      return null;
    } catch (error) {
      logger.error(`Error scanning for h-patterns in ${symbol}:`, error);
      return null;
    }
  }
  
  /**
   * Detect 30-minute pivot in candlestick data
   * @param {Array} candles - Array of candlestick data
   * @returns {Object|null} Pivot result or null
   */
  function detect30MinPivot(candles) {
    // We need at least 3 candles to detect a 30-minute pivot
    if (candles.length < 3) {
      return null;
    }
    
    // Get the last 3 candles
    const [c1, c2, c3] = candles.slice(-3);
    
    // Check for inside candles:
    // 1. Second candle is inside the first (high < c1.high && low > c1.low)
    // 2. Third candle breaks out with higher volume
    
    const secondIsInside = (c2.high <= c1.high) && (c2.low >= c1.low);
    
    if (!secondIsInside) {
      return null;
    }
    
    // Check for volume increase on the third candle
    const volumeIncrease = c3.volume > (c2.volume * 1.5); // 50% more volume
    
    if (!volumeIncrease) {
      return null;
    }
    
    // Check for breakout direction
    let direction = 'neutral';
    
    if (c3.close > c2.high) {
      direction = 'bullish';
    } else if (c3.close < c2.low) {
      direction = 'bearish';
    } else {
      // Not a strong enough breakout
      return null;
    }
    
    return {
      pattern: '30-minute pivot',
      direction,
      breakoutBar: {
        open: c3.open,
        high: c3.high,
        low: c3.low,
        close: c3.close,
        volume: c3.volume
      }
    };
  }
  
  /**
   * Scan for local pivot patterns
   * @param {string} symbol - Stock symbol
   * @returns {Object|null} Pivot pattern result or null
   */
  function scanLocalPivotPatterns(symbol) {
    try {
      const timeframes = getTimeframes();
      
      // Check each timeframe for pivot patterns
      for (const { barSize } of timeframes) {
        // Get last 20 candles for this timeframe
        const endDate = new Date();
        const startDate = new Date(endDate.getTime() - (24 * 60 * 60 * 1000)); // 24 hours ago
        const candles = db.getCandlesticks(symbol, barSize, startDate, endDate);
        
        if (candles.length >= 10) {
          // Check for pivot in the most recent candles
          const result = detect30MinPivot(candles.slice(-20));
          
          if (result) {
            return {
              pattern: 'pivot',
              timeframe: barSize,
              direction: result.direction,
              breakoutBar: result.breakoutBar,
              candles: candles.slice(-10), // Include the last 10 candles
              barsAgo: result.barsAgo
            };
          }
        }
      }
      
      return null;
    } catch (error) {
      logger.error(`Error scanning for pivot patterns in ${symbol}:`, error);
      return null;
    }
  }
  
  /**
   * Start monitoring a stock for patterns
   * @param {Object} stock - Stock object with symbol
   * @param {Function} callback - Callback function for when a pattern is detected
   */
  async function monitorStock(stock, callback) {
    if (monitoringJobs.has(stock.symbol)) {
      logger.warn(`Already monitoring ${stock.symbol}`);
      return;
    }
    
    logger.info(`Starting pattern monitoring for ${stock.symbol}`);
    
    try {
      // Initialize candlestick data for this symbol
      await initializeCandlestickData(stock.symbol);
      
      // Set up pattern detection interval (check every 5 minutes)
      const intervalId = setInterval(() => {
        try {
          // Check for patterns using our local candlestick database
          const hPatternResult = scanLocalHPatterns(stock.symbol);
          
          if (hPatternResult) {
            logger.info(`H-pattern detected in ${stock.symbol} on ${hPatternResult.timeframe} timeframe`);
            callback('h-pattern', {
              stock,
              pattern: 'h-pattern',
              direction: 'bearish',
              time: new Date(),
              lastCandles: hPatternResult.candles,
              timeframe: hPatternResult.timeframe,
              barsAgo: hPatternResult.barsAgo
            });
          }
          
          // Check for pivot patterns
          const pivotResult = scanLocalPivotPatterns(stock.symbol);
          
          if (pivotResult) {
            logger.info(`${pivotResult.timeframe} pivot detected in ${stock.symbol} (${pivotResult.direction})`);
            callback('pivot', {
              stock,
              pattern: `${pivotResult.timeframe} pivot`,
              direction: pivotResult.direction,
              time: new Date(),
              breakoutBar: pivotResult.breakoutBar,
              lastCandles: pivotResult.candles,
              timeframe: pivotResult.timeframe,
              barsAgo: pivotResult.barsAgo
            });
          }
        } catch (error) {
          logger.error(`Error checking patterns for ${stock.symbol}:`, error);
        }
      }, 5 * 60 * 1000); // Check every 5 minutes
      
      // Store the interval ID for cleanup
      monitoringJobs.set(stock.symbol, intervalId);
      
      // Set up a database cleanup job to run daily
      // This will delete data older than 3 days
      if (!monitoringJobs.has('db-cleanup')) {
        const cleanupInterval = setInterval(() => {
          try {
            const threeDaysAgo = new Date(Date.now() - (3 * 24 * 60 * 60 * 1000));
            db.deleteOldData(threeDaysAgo);
          } catch (error) {
            logger.error('Error cleaning up old database records:', error);
          }
        }, 24 * 60 * 60 * 1000); // Run once per day
        
        monitoringJobs.set('db-cleanup', cleanupInterval);
      }
      
    } catch (error) {
      logger.error(`Failed to set up monitoring for ${stock.symbol}:`, error);
    }
  }
  
  /**
   * Stop monitoring a stock
   * @param {string} symbol - Stock symbol
   */
  function stopMonitoring(symbol) {
    // Cancel pattern detection interval
    if (monitoringJobs.has(symbol)) {
      clearInterval(monitoringJobs.get(symbol));
      monitoringJobs.delete(symbol);
    }
    
    // Cancel market data subscription
    if (monitoringJobs.has(`${symbol}-marketdata`)) {
      const reqId = monitoringJobs.get(`${symbol}-marketdata`);
      ibkr.cancelMktData(reqId);
      monitoringJobs.delete(`${symbol}-marketdata`);
    }
    
    // Remove from current candles map
    if (currentCandles.has(symbol)) {
      currentCandles.delete(symbol);
    }
    
    logger.info(`Stopped monitoring ${symbol}`);
  }
  
  /**
   * Stop all monitoring jobs
   */
  function stopAllMonitoring() {
    // Get all unique symbols
    const symbols = new Set();
    
    for (const key of monitoringJobs.keys()) {
      if (!key.includes('-') && key !== 'db-cleanup') {
        symbols.add(key);
      }
    }
    
    // Stop monitoring each symbol
    for (const symbol of symbols) {
      stopMonitoring(symbol);
    }
    
    // Clear cleanup interval if it exists
    if (monitoringJobs.has('db-cleanup')) {
      clearInterval(monitoringJobs.get('db-cleanup'));
      monitoringJobs.delete('db-cleanup');
    }
    
    monitoringJobs.clear();
    currentCandles.clear();
    
    // Close database connection
    db.closeDatabase();
  }
  
  return {
    monitorStock,
    stopMonitoring,
    stopAllMonitoring
  };
}

module.exports = {
  setupPatternDetectors
}; 