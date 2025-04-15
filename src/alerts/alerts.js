const nodemailer = require('nodemailer');
const logger = require('../utils/logger');

/**
 * Set up the alert system
 * @returns {Object} Alert system functions
 */
function setupAlertSystem() {
  // Store recent alerts to avoid duplicates
  const recentAlerts = new Map();
  // Alert expiry time (10 minutes)
  const ALERT_EXPIRY = 10 * 60 * 1000;
  
  // Create email transporter if email alerts are enabled
  let emailTransporter = null;
  
  if (process.env.ENABLE_EMAIL_ALERTS === 'true') {
    try {
      emailTransporter = nodemailer.createTransport({
        host: process.env.SMTP_HOST,
        port: parseInt(process.env.SMTP_PORT) || 587,
        secure: process.env.SMTP_PORT === '465',
        auth: {
          user: process.env.SMTP_USER,
          pass: process.env.SMTP_PASS,
        },
      });
      
      logger.info('Email alerts enabled');
    } catch (error) {
      logger.error('Failed to set up email transporter:', error);
    }
  }
  
  /**
   * Send an email alert
   * @param {Object} alertData - Alert data
   * @returns {Promise<boolean>} Success status
   */
  async function sendEmailAlert(alertData) {
    if (!emailTransporter || !process.env.ALERT_EMAIL) {
      return false;
    }
    
    try {
      const { stock, pattern, direction, time, timeframe } = alertData;
      
      const subject = `Trading Alert: ${pattern} detected on ${stock.symbol} (${direction})`;
      
      let html = `
        <h2>Trading Pattern Alert</h2>
        <p><strong>Symbol:</strong> ${stock.symbol}</p>
        <p><strong>Pattern:</strong> ${pattern}</p>
        <p><strong>Timeframe:</strong> ${timeframe || '30 mins'}</p>
        <p><strong>Direction:</strong> ${direction}</p>
        <p><strong>Time:</strong> ${time.toLocaleString()}</p>
        <p><strong>Current Price:</strong> $${stock.price.toFixed(2)}</p>
      `;
      
      // Add more details depending on the pattern
      if (pattern.includes('h-pattern')) {
        html += `<p>H-pattern detected on ${timeframe || '30 min'} chart, indicating a potential breakdown.</p>`;
      } else if (pattern.includes('pivot')) {
        html += `<p>Pivot pattern detected on ${timeframe || '30 min'} chart with increased volume, indicating a potential ${direction} move.</p>`;
        
        if (alertData.breakoutBar) {
          const bar = alertData.breakoutBar;
          html += `
            <h3>Breakout Candle Details:</h3>
            <p>Open: $${bar.open.toFixed(2)}</p>
            <p>High: $${bar.high.toFixed(2)}</p>
            <p>Low: $${bar.low.toFixed(2)}</p>
            <p>Close: $${bar.close.toFixed(2)}</p>
            <p>Volume: ${bar.volume}</p>
          `;
        }
      }
      
      const mailOptions = {
        from: process.env.SMTP_USER,
        to: process.env.ALERT_EMAIL,
        subject,
        html,
      };
      
      await emailTransporter.sendMail(mailOptions);
      logger.info(`Email alert sent for ${stock.symbol} ${pattern}`);
      
      return true;
    } catch (error) {
      logger.error('Failed to send email alert:', error);
      return false;
    }
  }
  
  /**
   * Log alert to console
   * @param {Object} alertData - Alert data
   */
  function logAlert(alertData) {
    const { stock, pattern, direction, timeframe } = alertData;
    
    // Create a formatted alert message
    let alertMessage = `
--------------------------------------------------
PATTERN ALERT: ${pattern.toUpperCase()}
--------------------------------------------------
Symbol: ${stock.symbol}
Timeframe: ${timeframe || '30 mins'}
Direction: ${direction}
Price: $${stock.price.toFixed(2)}
Time: ${new Date().toLocaleString()}
--------------------------------------------------
    `;
    
    // Add pattern-specific details
    if (pattern.includes('h-pattern')) {
      alertMessage += `
H-Pattern Details:
- Detected on ${timeframe || '30 min'} chart
- Pattern indicates a potential breakdown
- Consider watching for confirmation
`;
    } else if (pattern.includes('pivot')) {
      alertMessage += `
Pivot Pattern Details:
- Detected on ${timeframe || '30 min'} chart
- Direction: ${direction}
- High volume breakout from inside bars
- ${direction === 'bullish' ? 'Potential upside movement' : 'Potential downside movement'}
`;
    }
    
    console.log(alertMessage);
  }
  
  /**
   * Send an alert for a detected pattern
   * @param {Object} stock - Stock object
   * @param {string} pattern - Pattern name
   * @param {Object} details - Pattern details
   */
  async function sendAlert(stock, pattern, details) {
    // Create alert key that includes timeframe to avoid duplicates
    // A pattern might appear at multiple timeframes
    const timeframe = details.timeframe || '30 mins';
    const alertKey = `${stock.symbol}-${pattern}-${timeframe}`;
    
    // Check if we've already alerted on this recently
    if (recentAlerts.has(alertKey)) {
      const lastAlert = recentAlerts.get(alertKey);
      const elapsed = Date.now() - lastAlert;
      
      // If less than expiry time has passed, skip this alert
      if (elapsed < ALERT_EXPIRY) {
        logger.debug(`Skipping duplicate alert for ${stock.symbol} ${pattern} on ${timeframe} (${Math.round(elapsed / 1000)}s elapsed)`);
        return;
      }
    }
    
    // Update recent alerts
    recentAlerts.set(alertKey, Date.now());
    
    // Log to console
    logAlert({ ...details, stock, pattern });
    
    // Send email if enabled
    if (process.env.ENABLE_EMAIL_ALERTS === 'true') {
      await sendEmailAlert({ ...details, stock, pattern });
    }
  }
  
  /**
   * Clean up expired alerts
   */
  function cleanupExpiredAlerts() {
    const now = Date.now();
    
    for (const [key, timestamp] of recentAlerts.entries()) {
      if (now - timestamp > ALERT_EXPIRY) {
        recentAlerts.delete(key);
      }
    }
  }
  
  // Set up periodic cleanup of expired alerts
  setInterval(cleanupExpiredAlerts, 5 * 60 * 1000); // Clean up every 5 minutes
  
  return {
    sendAlert,
  };
}

module.exports = {
  setupAlertSystem,
}; 