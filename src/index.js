require('dotenv').config();
const express = require('express');
const bodyParser = require('body-parser');
const { setupIBKRConnection } = require('./api/ibkr');
const { startStockScreener } = require('./screener/screener');
const { setupPatternDetectors } = require('./patterns/detector');
const { setupAlertSystem } = require('./alerts/alerts');
const logger = require('./utils/logger');

const app = express();
const PORT = process.env.PORT || 3000;

// Set up middleware
app.use(bodyParser.json());
app.use(express.static('public'));

// Initialize IBKR connection
let ibkrClient;
let patternDetectors;
let alertSystem;
let monitoredStocks = new Map(); // Track currently monitored stocks

async function startApp() {
  try {
    // Connect to IBKR
    ibkrClient = await setupIBKRConnection();
    logger.info('Successfully connected to IBKR');

    // Initialize pattern detection system
    patternDetectors = setupPatternDetectors(ibkrClient);
    
    // Initialize alert system
    alertSystem = setupAlertSystem();
    
    // Start stock screener to get initial list of top stocks
    const topStocks = await startStockScreener(ibkrClient);
    
    // Start monitoring the top stocks
    for (const stock of topStocks) {
      await subscribeToStock(stock);
    }

    // Set up API endpoints
    setupApiEndpoints();
    
    // Start web server
    app.listen(PORT, () => {
      logger.info(`Server running on port ${PORT}`);
    });
    
  } catch (error) {
    logger.error('Failed to start application:', error);
    process.exit(1);
  }
}

/**
 * Subscribe to a new stock for pattern monitoring
 * @param {Object} stock - Stock object with symbol and other properties
 * @returns {Promise<boolean>} Success status
 */
async function subscribeToStock(stock) {
  try {
    // Skip if already monitoring
    if (monitoredStocks.has(stock.symbol)) {
      logger.info(`Already monitoring ${stock.symbol}`);
      return true;
    }
    
    // Start monitoring this stock
    await patternDetectors.monitorStock(stock, (pattern, details) => {
      alertSystem.sendAlert(stock, pattern, details);
      logger.info(`Pattern detected: ${pattern} on ${stock.symbol}`);
    });
    
    // Add to monitored stocks
    monitoredStocks.set(stock.symbol, stock);
    logger.info(`Started monitoring ${stock.symbol}`);
    return true;
  } catch (error) {
    logger.error(`Failed to subscribe to ${stock.symbol}:`, error);
    return false;
  }
}

/**
 * Unsubscribe from a stock
 * @param {string} symbol - Stock symbol
 * @returns {boolean} Success status
 */
function unsubscribeFromStock(symbol) {
  try {
    // Skip if not monitoring
    if (!monitoredStocks.has(symbol)) {
      logger.info(`Not monitoring ${symbol}`);
      return true;
    }
    
    // Stop monitoring this stock
    patternDetectors.stopMonitoring(symbol);
    
    // Remove from monitored stocks
    monitoredStocks.delete(symbol);
    logger.info(`Stopped monitoring ${symbol}`);
    return true;
  } catch (error) {
    logger.error(`Failed to unsubscribe from ${symbol}:`, error);
    return false;
  }
}

/**
 * Set up API endpoints for the web server
 */
function setupApiEndpoints() {
  // Health check endpoint
  app.get('/health', (req, res) => {
    res.json({ 
      status: 'ok', 
      connected: ibkrClient.connected,
      monitoredStocksCount: monitoredStocks.size
    });
  });

  // Get list of monitored stocks
  app.get('/stocks', (req, res) => {
    const stocks = Array.from(monitoredStocks.values()).map(s => ({
      symbol: s.symbol,
      price: s.price,
      volume: s.volume,
      volatility: s.volatility,
      monitoring: true
    }));
    
    res.json({ stocks });
  });
  
  // Subscribe to a new stock
  app.post('/stocks/subscribe', async (req, res) => {
    try {
      const { symbol } = req.body;
      
      if (!symbol) {
        return res.status(400).json({ error: 'Symbol is required' });
      }
      
      // Check if already monitoring
      if (monitoredStocks.has(symbol)) {
        return res.json({ 
          success: true, 
          message: `Already monitoring ${symbol}`,
          monitoring: true
        });
      }
      
      // Get stock data
      const stockData = await getStockData(symbol);
      
      if (!stockData) {
        return res.status(400).json({ 
          error: `Failed to get data for ${symbol}` 
        });
      }
      
      // Subscribe to this stock
      const success = await subscribeToStock(stockData);
      
      res.json({ 
        success, 
        message: success ? `Now monitoring ${symbol}` : `Failed to monitor ${symbol}`,
        monitoring: success
      });
    } catch (error) {
      logger.error('Error in subscribe endpoint:', error);
      res.status(500).json({ error: error.message });
    }
  });
  
  // Unsubscribe from a stock
  app.post('/stocks/unsubscribe', (req, res) => {
    try {
      const { symbol } = req.body;
      
      if (!symbol) {
        return res.status(400).json({ error: 'Symbol is required' });
      }
      
      // Check if monitoring
      if (!monitoredStocks.has(symbol)) {
        return res.json({ 
          success: true, 
          message: `Not monitoring ${symbol}`,
          monitoring: false
        });
      }
      
      // Unsubscribe from this stock
      const success = unsubscribeFromStock(symbol);
      
      res.json({ 
        success, 
        message: success ? `Stopped monitoring ${symbol}` : `Failed to stop monitoring ${symbol}`,
        monitoring: !success
      });
    } catch (error) {
      logger.error('Error in unsubscribe endpoint:', error);
      res.status(500).json({ error: error.message });
    }
  });
}

/**
 * Get data for a stock symbol
 * @param {string} symbol - Stock symbol
 * @returns {Promise<Object|null>} Stock data or null if not found
 */
async function getStockData(symbol) {
  try {
    // Get market data for this symbol
    const { getMarketData } = require('./api/ibkr');
    const marketData = await getMarketData(ibkrClient, symbol);
    
    if (!marketData) {
      return null;
    }
    
    // Create a basic stock object (the screener would normally provide more data)
    return {
      symbol,
      price: marketData.lastPrice,
      volume: marketData.volume,
      volatility: 0, // We don't have this from market data alone
      marketCap: marketData.lastPrice * marketData.volume * 20, // Rough estimate
      score: 0 // Not scored
    };
  } catch (error) {
    logger.error(`Failed to get data for ${symbol}:`, error);
    return null;
  }
}

// Handle graceful shutdown
process.on('SIGINT', async () => {
  logger.info('Shutting down...');
  if (patternDetectors) {
    patternDetectors.stopAllMonitoring();
  }
  if (ibkrClient && ibkrClient.connected) {
    await ibkrClient.disconnect();
  }
  process.exit(0);
});

// Start the application
startApp().catch(error => {
  logger.error('Failed to start application:', error);
  process.exit(1);
}); 