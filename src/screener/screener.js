const fetch = require('node-fetch');
const { getHistoricalData, getMarketData } = require('../api/ibkr');
const logger = require('../utils/logger');

// List of major US indices components to screen
const INDICES_COMPONENTS = {
  'SPY': 'S&P 500',
  'QQQ': 'NASDAQ-100',
  'DIA': 'Dow Jones Industrial Average',
  'IWM': 'Russell 2000',
};

/**
 * Fetch the components of major indices
 * @returns {Promise<Array>} List of stock symbols
 */
async function fetchIndexComponents() {
  try {
    // In a real implementation, this would fetch from a proper API
    // For this example, we'll use a hardcoded list of top stocks
    const topStocks = [
      'AAPL', 'MSFT', 'AMZN', 'GOOGL', 'GOOG', 'META', 'TSLA', 'NVDA', 'BRK.B', 'UNH', 
      'JNJ', 'JPM', 'V', 'PG', 'XOM', 'HD', 'CVX', 'MA', 'BAC', 'ABBV', 
      'PFE', 'AVGO', 'COST', 'DIS', 'KO', 'CSCO', 'ADBE', 'ORCL', 'TMO', 'ACN',
      'MRK', 'INTC', 'ABT', 'PEP', 'WMT', 'CRM', 'LLY', 'VZ', 'NKE', 'CMCSA',
      'AMD', 'QCOM', 'TXN', 'DHR', 'PM', 'NEE', 'T', 'UPS', 'BMY', 'RTX', 'ROOT', 'PLTR', 
      'SPY', 'QQQ', 'DIA', 'IWM'
    ];
    
    logger.info(`Fetched ${topStocks.length} stock symbols from indices`);
    return topStocks;
  } catch (error) {
    logger.error('Error fetching index components:', error);
    throw error;
  }
}

/**
 * Calculate stock metrics for screening
 * @param {Object} ibkr - The IBKR client
 * @param {string} symbol - Stock symbol
 * @returns {Promise<Object>} Stock with metrics
 */
async function calculateStockMetrics(ibkr, symbol) {
  try {
    // Get historical data for volatility calculation
    const historicalData = await getHistoricalData(ibkr, symbol, '5 D', '30 mins');
    
    // Get current market data
    const marketData = await getMarketData(ibkr, symbol);
    
    // Calculate daily returns for volatility
    const returns = [];
    for (let i = 1; i < historicalData.length; i++) {
      const prevClose = historicalData[i - 1].close;
      const currClose = historicalData[i].close;
      returns.push((currClose - prevClose) / prevClose);
    }
    
    // Calculate volatility (standard deviation of returns)
    const mean = returns.reduce((sum, value) => sum + value, 0) / returns.length;
    const variance = returns.reduce((sum, value) => sum + Math.pow(value - mean, 2), 0) / returns.length;
    const volatility = Math.sqrt(variance);
    
    // Use average daily volume from historical data
    const avgVolume = historicalData.reduce((sum, bar) => sum + bar.volume, 0) / historicalData.length;
    
    // Estimate market cap (in a real implementation, this would come from fundamental data)
    // Here we use a dummy value based on price
    const estimatedMarketCap = marketData.lastPrice * avgVolume * 20;
    
    return {
      symbol,
      price: marketData.lastPrice,
      volume: avgVolume,
      volatility,
      marketCap: estimatedMarketCap,
    };
  } catch (error) {
    logger.error(`Error calculating metrics for ${symbol}:`, error);
    // Return null for failed calculations
    return null;
  }
}

/**
 * Start the stock screener to find top stocks
 * @param {Object} ibkr - The IBKR client
 * @returns {Promise<Array>} List of top stocks with metrics
 */
async function startStockScreener(ibkr) {
  try {
    logger.info('Starting stock screener');
    
    // Fetch components of major indices
    const allSymbols = await fetchIndexComponents();
    
    // Calculate metrics for each stock (in batches to avoid overwhelming the API)
    const batchSize = 5;
    const stocksWithMetrics = [];
    
    for (let i = 0; i < allSymbols.length; i += batchSize) {
      const batch = allSymbols.slice(i, i + batchSize);
      logger.info(`Processing batch ${i / batchSize + 1} of ${Math.ceil(allSymbols.length / batchSize)}`);
      
      const batchPromises = batch.map(symbol => calculateStockMetrics(ibkr, symbol));
      const batchResults = await Promise.all(batchPromises);
      
      // Filter out null results and add valid ones to the list
      batchResults.forEach(stock => {
        if (stock !== null) {
          stocksWithMetrics.push(stock);
        }
      });
    }
    
    // Get minimum thresholds from environment variables
    const minMarketCap = parseFloat(process.env.MIN_MARKET_CAP) || 1000000000; // $1B
    const minDailyVolume = parseFloat(process.env.MIN_DAILY_VOLUME) || 1000000; // 1M shares
    const minPrice = parseFloat(process.env.MIN_PRICE) || 5; // $5
    
    // Apply filters
    const filteredStocks = stocksWithMetrics.filter(stock => 
      stock.marketCap >= minMarketCap &&
      stock.volume >= minDailyVolume &&
      stock.price >= minPrice
    );
    
    // Create a combined score for ranking
    // 40% weight to volatility, 30% to volume, 30% to market cap
    filteredStocks.forEach(stock => {
      stock.score = (
        (stock.volatility * 40) + 
        (stock.volume / 1000000 * 30) + 
        (stock.marketCap / 1000000000 * 30)
      );
    });
    
    // Sort by score (descending)
    filteredStocks.sort((a, b) => b.score - a.score);
    
    // Get the top N stocks
    const topStocksCount = parseInt(process.env.TOP_STOCKS_COUNT) || 25;
    const topStocks = filteredStocks.slice(0, topStocksCount);
    
    logger.info(`Selected ${topStocks.length} top stocks for monitoring`);
    
    return topStocks;
  } catch (error) {
    logger.error('Error in stock screener:', error);
    throw error;
  }
}

module.exports = {
  startStockScreener,
}; 