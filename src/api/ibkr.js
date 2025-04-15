const IB = require('ib');
const logger = require('../utils/logger');

/**
 * Connect to Interactive Brokers TWS or Gateway
 * @returns {Promise<Object>} The IBKR client instance
 */
function setupIBKRConnection() {
  return new Promise((resolve, reject) => {
    try {
      const host = process.env.IBKR_HOST || '127.0.0.1';
      const port = parseInt(process.env.IBKR_PORT) || 7496;
      const clientId = parseInt(process.env.IBKR_CLIENT_ID) || 1;
      
      logger.info(`Connecting to IBKR at ${host}:${port} with client ID ${clientId}`);
      
      const ibkr = new IB({
        host,
        port,
        clientId,
      });
      
      // Set up event handlers
      ibkr.on('error', (err) => {
        logger.error('IBKR error:', err);
      });
      
      ibkr.on('connected', () => {
        logger.info('Connected to IBKR');
        resolve(ibkr);
      });
      
      ibkr.on('disconnected', () => {
        logger.warn('Disconnected from IBKR');
      });
      
      ibkr.on('server', (version, connectionTime) => {
        logger.info(`IBKR server version: ${version}, connection time: ${connectionTime}`);
      });
      
      // Connect to IBKR
      ibkr.connect();
      
      // Timeout if connection takes too long
      setTimeout(() => {
        if (!ibkr.connected) {
          reject(new Error('Connection to IBKR timed out'));
        }
      }, 10000);
      
    } catch (error) {
      logger.error('Error setting up IBKR connection:', error);
      reject(error);
    }
  });
}

/**
 * Get historical data for a symbol
 * @param {Object} ibkr - The IBKR client
 * @param {string} symbol - The stock symbol
 * @param {string} duration - The duration of historical data (e.g., '1 D', '1 W')
 * @param {string} barSize - The bar size (e.g., '1 min', '5 mins', '30 mins')
 * @returns {Promise<Array>} Array of historical data points
 */
function getHistoricalData(ibkr, symbol, duration = '1 D', barSize = '30 mins') {
  return new Promise((resolve, reject) => {
    try {
      const reqId = Math.floor(Math.random() * 1000000);
      const data = [];
      
      ibkr.on('historicalData', (reqIdResponse, date, open, high, low, close, volume) => {
        if (reqIdResponse === reqId) {
          // If date is not 'finished', add to data array
          if (date !== 'finished') {
            data.push({
              date: date.includes('  ') ? new Date(parseInt(date) * 1000) : new Date(date),
              open,
              high,
              low,
              close,
              volume,
            });
          } else {
            // Sort data by date (oldest first)
            data.sort((a, b) => a.date - b.date);
            
            resolve(data);
          }
        }
      });
      
      // Request historical data
      ibkr.reqHistoricalData(
        reqId,
        {
          symbol,
          secType: 'STK',
          exchange: 'SMART',
          currency: 'USD',
        },
        '', // End date/time (empty for latest data)
        duration,
        barSize,
        'TRADES',
        1, // Regular trading hours (1 = true, 0 = false)
        1, // Data format (1 = bars)
        false // Keep up to date (false for historical data)
      );
      
      // Timeout if request takes too long
      setTimeout(() => {
        reject(new Error(`Historical data request for ${symbol} timed out`));
      }, 60000);
      
    } catch (error) {
      logger.error(`Error getting historical data for ${symbol}:`, error);
      reject(error);
    }
  });
}

/**
 * Get market data for a symbol
 * @param {Object} ibkr - The IBKR client
 * @param {string} symbol - The stock symbol
 * @returns {Promise<Object>} Market data for the symbol
 */
function getMarketData(ibkr, symbol) {
  return new Promise((resolve, reject) => {
    try {
      const reqId = Math.floor(Math.random() * 1000000);
      const marketData = {
        symbol,
        lastPrice: null,
        volume: null,
      };
      
      // Set up subscription to market data
      ibkr.on('tickPrice', (tickerId, field, price) => {
        if (tickerId === reqId) {
          // Field 4 is last price
          if (field === 4) {
            marketData.lastPrice = price;
            
            // If we have all the data we need, resolve
            if (marketData.volume !== null) {
              resolve(marketData);
              ibkr.cancelMktData(reqId);
            }
          }
        }
      });
      
      ibkr.on('tickSize', (tickerId, field, size) => {
        if (tickerId === reqId) {
          // Field 8 is volume
          if (field === 8) {
            marketData.volume = size;
            
            // If we have all the data we need, resolve
            if (marketData.lastPrice !== null) {
              resolve(marketData);
              ibkr.cancelMktData(reqId);
            }
          }
        }
      });
      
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
      
      // Timeout if request takes too long
      setTimeout(() => {
        ibkr.cancelMktData(reqId);
        reject(new Error(`Market data request for ${symbol} timed out`));
      }, 10000);
      
    } catch (error) {
      logger.error(`Error getting market data for ${symbol}:`, error);
      reject(error);
    }
  });
}

module.exports = {
  setupIBKRConnection,
  getHistoricalData,
  getMarketData,
}; 