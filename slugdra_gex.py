import yfinance as yf
import pandas as pd
import numpy as np
from scipy.stats import norm
from datetime import datetime
import logging

logger = logging.getLogger("SlugdraGEX")

def get_gamma(S, K, T, r, sigma):
    """Calculates Option Gamma using Black-Scholes."""
    if sigma <= 0 or T <= 0: return 0
    d1 = (np.log(S / K) + (r + 0.5 * sigma**2) * T) / (sigma * np.sqrt(T))
    gamma = norm.pdf(d1) / (S * sigma * np.sqrt(T))
    return gamma

def calculate_current_gex(ticker_symbol="QQQ"):
    """
    Estimates total Dealer Gamma Exposure (GEX) using the first 5 expirations.
    Returns: label ('STABLE' or 'ACCELERATING') and total notional GEX value.
    """
    try:
        ticker = yf.Ticker(ticker_symbol)
        # 1. Get Spot Price
        hist = ticker.history(period="1d")
        if hist.empty: return "STABLE", 0
        spot = hist['Close'].iloc[-1]
        
        # 2. Get Expirations
        expirations = ticker.options
        if not expirations: return "STABLE", 0
        
        total_gex = 0
        r = 0.04 # 4% Risk-free rate
        
        # Process top 3 expirations (highest volume/relevance)
        for exp in expirations[:3]:
            opt = ticker.option_chain(exp)
            expiry_dt = datetime.strptime(exp, '%Y-%m-%d')
            T = (expiry_dt - datetime.now()).days / 365.0
            if T <= 0: T = 0.00001
            
            # Process Calls (Dealers are Long Calls -> Positive Gamma)
            calls = opt.calls
            calls['gamma'] = calls.apply(lambda row: get_gamma(spot, row['strike'], T, r, row['impliedVolatility']), axis=1)
            total_gex += (calls['gamma'] * calls['openInterest'] * 100 * spot * 0.01).sum()
            
            # Process Puts (Dealers are Short Puts -> Negative Gamma)
            puts = opt.puts
            puts['gamma'] = puts.apply(lambda row: get_gamma(spot, row['strike'], T, r, row['impliedVolatility']), axis=1)
            total_gex -= (puts['gamma'] * puts['openInterest'] * 100 * spot * 0.01).sum()
            
        # 3. Determine Regime
        # Simple threshold: If total GEX is negative or significantly dropping, it's a volatility vacuum.
        # For QQQ, stable gravity usually resides in the Billions.
        if total_gex < 0:
            return "ACCELERATING", total_gex
        else:
            return "STABLE", total_gex
            
    except Exception as e:
        logger.error(f"GEX Calculation failed: {e}")
        return "STABLE", 0

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    regime, val = calculate_current_gex("QQQ")
    print(f"Ticker: QQQ | Regime: {regime} | Notional GEX: ${val/1e6:.2f}M")
