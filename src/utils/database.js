const Database = require('better-sqlite3');
const path = require('path');
const fs = require('fs');
const logger = require('./logger');

// Create a data directory if it doesn't exist
const dataDir = path.join(process.cwd(), 'data');
if (!fs.existsSync(dataDir)) {
  fs.mkdirSync(dataDir, { recursive: true });
}

// Connect to the database
const dbPath = path.join(dataDir, 'candlestick.db');
const db = new Database(dbPath);

// Initialize the database
function initializeDatabase() {
  logger.info(`Initializing SQLite database at ${dbPath}`);
  
  // Create table for candlestick data
  db.prepare(`
    CREATE TABLE IF NOT EXISTS candlesticks (
      symbol TEXT NOT NULL,
      timeframe TEXT NOT NULL, 
      time INTEGER NOT NULL,
      open REAL NOT NULL,
      high REAL NOT NULL,
      low REAL NOT NULL,
      close REAL NOT NULL,
      volume INTEGER NOT NULL,
      PRIMARY KEY (symbol, timeframe, time)
    )
  `).run();

  // Create index on symbol and timeframe for faster queries
  db.prepare(`
    CREATE INDEX IF NOT EXISTS idx_symbol_timeframe 
    ON candlesticks (symbol, timeframe)
  `).run();
  
  logger.info('Database initialized successfully');
}

/**
 * Save candlestick data to the database
 * @param {string} symbol - Stock symbol
 * @param {string} timeframe - Timeframe (e.g., '5 mins', '1 hour')
 * @param {Array} candles - Array of candlestick data
 */
function saveCandlesticks(symbol, timeframe, candles) {
  const insert = db.prepare(`
    INSERT OR REPLACE INTO candlesticks 
    (symbol, timeframe, time, open, high, low, close, volume) 
    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
  `);

  const insertMany = db.transaction((symbol, timeframe, candles) => {
    for (const candle of candles) {
      insert.run(
        symbol,
        timeframe,
        candle.date.getTime(),
        candle.open,
        candle.high,
        candle.low,
        candle.close,
        candle.volume
      );
    }
  });

  insertMany(symbol, timeframe, candles);
}

/**
 * Get candlestick data from the database
 * @param {string} symbol - Stock symbol
 * @param {string} timeframe - Timeframe (e.g., '5 mins', '1 hour')
 * @param {Date} startDate - Start date for the query (optional)
 * @param {Date} endDate - End date for the query (optional)
 * @returns {Array} Array of candlestick data
 */
function getCandlesticks(symbol, timeframe, startDate = null, endDate = null) {
  let query = `
    SELECT * FROM candlesticks 
    WHERE symbol = ? AND timeframe = ?
  `;
  const params = [symbol, timeframe];

  if (startDate) {
    query += ' AND time >= ?';
    params.push(startDate.getTime());
  }

  if (endDate) {
    query += ' AND time <= ?';
    params.push(endDate.getTime());
  }

  query += ' ORDER BY time ASC';

  const rows = db.prepare(query).all(params);
  
  // Convert database rows to candlestick objects
  return rows.map(row => ({
    date: new Date(row.time),
    open: row.open,
    high: row.high,
    low: row.low,
    close: row.close,
    volume: row.volume
  }));
}

/**
 * Delete old candlestick data
 * @param {Date} olderThan - Delete data older than this date
 */
function deleteOldData(olderThan) {
  const time = olderThan.getTime();
  const result = db.prepare('DELETE FROM candlesticks WHERE time < ?').run(time);
  logger.info(`Deleted ${result.changes} old candlestick records`);
}

/**
 * Get all available symbols in the database
 * @returns {Array} Array of symbols
 */
function getAllSymbols() {
  const rows = db.prepare('SELECT DISTINCT symbol FROM candlesticks').all();
  return rows.map(row => row.symbol);
}

/**
 * Clean up database when application shuts down
 */
function closeDatabase() {
  if (db) {
    logger.info('Closing database connection');
    db.close();
  }
}

module.exports = {
  initializeDatabase,
  saveCandlesticks,
  getCandlesticks,
  deleteOldData,
  getAllSymbols,
  closeDatabase
}; 