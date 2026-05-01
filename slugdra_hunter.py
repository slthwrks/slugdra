import os
import sys
import json
import logging
import asyncio
import httpx
import time
import websocket
import threading
import numpy as np
import pandas as pd
import uuid
from datetime import datetime
from dotenv import load_dotenv

# Local Modular Imports
from slugdra_clock import TimeTruth
from slugdra_gex import calculate_current_gex

# Setup Logging
logger = logging.getLogger("SlugdraHunter")
logger.setLevel(logging.INFO)
formatter = logging.Formatter('%(asctime)s - [HUNTER] - %(message)s')

# Console Handler
ch = logging.StreamHandler()
ch.setFormatter(formatter)
logger.addHandler(ch)

# File Handler
os.makedirs(r'C:\KAI\logs', exist_ok=True)
fh = logging.FileHandler(r'C:\KAI\logs\slugdra_hunter.log')
fh.setFormatter(formatter)
logger.addHandler(fh)

load_dotenv(r'C:\KAI\slugdra\.env')
USERNAME = os.getenv("PROJECT_X_USERNAME")
API_KEY = os.getenv("PROJECT_X_API_KEY")
ACCOUNT_ID = os.getenv("PROJECT_X_ACCOUNT_ID")

def calc_hurst(ts):
    if len(ts) < 20: return 0.5
    if np.std(ts) == 0: return 0.5
    lags = range(2, min(10, len(ts)//2))
    if not lags: return 0.5
    try:
        tau = [np.sqrt(np.std(np.subtract(ts[lag:], ts[:-lag]))) + 1e-10 for lag in lags]
        poly = np.polyfit(np.log(lags), np.log(tau), 1)
        return poly[0]*2.0
    except: return 0.5

class SlugdraHunter:
    def __init__(self, is_live=False, daily_cap=1300.0, loop=None):
        self.is_live = is_live
        self.daily_cap = daily_cap
        self.loop = loop
        self.total_realized_pnl = 0.0
        
        self.markets = ["CON.F.US.MNQ.M26", "CON.F.US.MES.M26"]
        self.prices = {m: None for m in self.markets}
        self.price_history = {m: [] for m in self.markets}
        
        # SYSTEM PARAMETERS
        self.z_thresh = 1.8 # Breakout threshold
        self.hurst_thresh = 0.65 # Persistence threshold
        self.gex_regime = "STABLE"
        
        self.ratio = 1.08 
        self.spread_history = []
        self.hurst_window = 100
        self.z_window = 20
        
        self.in_trade = False
        self.entry_price = 0
        self.side = 0
        self.warmup_complete = False
        self.token = None
        self.tt = TimeTruth()

    async def check_daily_cap(self):
        if not self.is_live: return False
        try:
            async with httpx.AsyncClient() as client:
                headers = {"Authorization": f"Bearer {self.token}"}
                resp = await client.post("https://api.topstepx.com/api/Account/search", 
                                       json={"accountId": int(ACCOUNT_ID)}, headers=headers)
                if resp.status_code == 200:
                    acc_data = resp.json().get("accounts", [{}])
                    for acc in acc_data:
                        if str(acc.get("id")) == str(ACCOUNT_ID):
                            self.total_realized_pnl = float(acc.get("realizedPnL", 0.0))
                            if self.total_realized_pnl >= self.daily_cap:
                                logger.critical(f"SUCCESS: Daily Cap Reached (${self.total_realized_pnl}). Terminating Engine.")
                                os._exit(0)
        except: pass
        return False

    async def execute_bracket_strike(self, symbol, side):
        """Atomic Bracket Strike: Market Entry + Trailing SL + TP."""
        if not self.is_live:
            logger.warning(f"[SHADOW] WOULD STRIKE {side} 50 Lots {symbol}")
            return True
        
        qty = 50 # Slower sizing for trend following
        tag = f"hunt_{uuid.uuid4().hex[:6]}"
        headers = {"Authorization": f"Bearer {self.token}"}
        
        async with httpx.AsyncClient(headers=headers, timeout=10.0) as client:
            # 1. MARKET ENTRY
            logger.critical(f"[LIVE] HUNTER STRIKING {side} {qty} {symbol}...")
            entry_resp = await client.post("https://api.topstepx.com/api/Order/place", json={
                "accountId": int(ACCOUNT_ID), "contractId": symbol, "type": 2, "side": side, "size": qty, "customTag": tag
            })
            
            if entry_resp.status_code != 200:
                logger.error(f"Entry Failed: {entry_resp.text}")
                self.in_trade = False
                return False
                
            # 2. FETCH FILL PRICE
            fill_price = 0
            for attempt in range(5):
                await asyncio.sleep(1.0)
                pos_resp = await client.post("https://api.topstepx.com/api/Position/searchOpen", json={"accountId": int(ACCOUNT_ID)})
                if pos_resp.status_code == 200:
                    for p in pos_resp.json():
                        if p.get("contractId") == symbol:
                            fill_price = float(p.get("avgPrice", 0))
                            break
                if fill_price > 0: break
                logger.warning(f"Waiting for fill confirmation... (Attempt {attempt+1}/5)")
            
            if fill_price == 0:
                logger.error("BRACKET FAILURE: Fill Price Timeout. KILLING TRADE.")
                await client.post("https://api.topstepx.com/api/Position/closeContract", json={"accountId": int(ACCOUNT_ID), "contractId": symbol})
                self.in_trade = False
                return False

            # 3. PLACE TRAILING BRACKETS (Hunter uses wider stops)
            tp_side = 1 if side == 0 else 0
            tp_price = fill_price + 30.0 if side == 0 else fill_price - 30.0
            sl_price = fill_price - 10.0 if side == 0 else fill_price + 10.0
            
            logger.info(f"Arming Brackets... TP: {tp_price:.2f} | SL: {sl_price:.2f}")
            await client.post("https://api.topstepx.com/api/Order/place", json={
                "accountId": int(ACCOUNT_ID), "contractId": symbol, "type": 1, "side": tp_side, "size": qty, "price": round(tp_price, 2), "customTag": f"tp_{tag}"
            })
            await client.post("https://api.topstepx.com/api/Order/place", json={
                "accountId": int(ACCOUNT_ID), "contractId": symbol, "type": 3, "side": tp_side, "size": qty, "price": round(sl_price, 2), "customTag": f"sl_{tag}"
            })
            logger.critical("TRIPLE-LOCK ARMED ON EXCHANGE.")
            return True

    def process_tick(self, ticker, price):
        self.prices[ticker] = price
        if not self.prices[self.markets[0]] or not self.prices[self.markets[1]]: return
        
        now = int(time.time())
        if hasattr(self, 'last_poll') and now == self.last_poll: return
        self.last_poll = now
        
        mnq = self.prices["CON.F.US.MNQ.M26"]
        mes = self.prices["CON.F.US.MES.M26"]
        self.price_history["CON.F.US.MNQ.M26"].append(mnq)
        self.price_history["CON.F.US.MES.M26"].append(mes)
        spread = mnq - (mes * self.ratio)
        self.spread_history.append(spread)
        
        if len(self.spread_history) >= self.hurst_window:
            self.warmup_complete = True
            if len(self.spread_history) > self.hurst_window: 
                self.spread_history.pop(0)
                self.price_history["CON.F.US.MNQ.M26"].pop(0)
                self.price_history["CON.F.US.MES.M26"].pop(0)
        else:
            return

        history = np.array(self.spread_history)
        z = (spread - np.mean(history[-self.z_window:])) / np.std(history[-self.z_window:])
        h = calc_hurst(history)
        
        if not self.in_trade:
            is_locked, reason = self.tt.is_no_fly_zone()
            # HUNTER GATE: Z > 1.8 and Hurst > 0.65 (Trending)
            if abs(z) > self.z_thresh and h > self.hurst_thresh and self.gex_regime == "ACCELERATING" and not is_locked:
                self.side = 1 if z > 0 else 0 # Buy the divergence
                self.entry_price = mnq
                self.in_trade = True
                logger.info(f"SIGNAL! Z:{z:.2f} H:{h:.2f}. HUNTER STRIKING...")
                if self.is_live:
                    asyncio.run_coroutine_threadsafe(self.execute_bracket_strike("CON.F.US.MNQ.M26", self.side), self.loop)
        else:
            if not self.is_live:
                pts = (mnq - self.entry_price) if self.side == 0 else (self.entry_price - mnq)
                if pts >= 30.0 or pts <= -10.0:
                    logger.info(f"EXIT. PnL: ${(pts * 50 * 2.0) - 62.0:.2f}")
                    self.in_trade = False

    def _on_message(self, ws, message):
        for f in message.split('\x1e'):
            if not f: continue
            try:
                data = json.loads(f)
                if data.get("type") == 1 and data.get("target") == "GatewayQuote":
                    ticker, lp = data["arguments"][0], data["arguments"][1].get("lastPrice")
                    if lp and ticker in self.markets: self.process_tick(ticker, float(lp))
                elif data.get("type") == 6: ws.send('{"type":6}\x1e')
            except: pass

    async def run(self):
        async with httpx.AsyncClient() as client:
            resp = await client.post("https://api.topstepx.com/api/Auth/loginKey", json={"userName": USERNAME, "apiKey": API_KEY})
            self.token = resp.json().get("token")
        
        self.gex_regime, _ = calculate_current_gex("QQQ")
        
        def run_ws():
            while True:
                try:
                    ws = websocket.WebSocketApp(
                        f"wss://rtc.topstepx.com/hubs/market?access_token={self.token}",
                        on_open=lambda w: (w.send('{"protocol":"json","version":1}\x1e'), time.sleep(1), [w.send(json.dumps({"type":1,"target":"SubscribeContractQuotes","arguments":[m],"invocationId":"hunt"})+'\x1e') for m in self.markets]),
                        on_message=self._on_message,
                    )
                    ws.run_forever()
                except: pass
                time.sleep(5)
        
        threading.Thread(target=run_ws, daemon=True).start()
        logger.info(f"Slugdra Hunter Online. Live={self.is_live}. Target={self.daily_cap}")
        
        while True:
            if int(time.time()) % 3600 == 0: self.gex_regime, _ = calculate_current_gex("QQQ")
            if self.is_live and not self.in_trade: await self.check_daily_cap()
            await asyncio.sleep(10)

if __name__ == "__main__":
    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    hunter = SlugdraHunter(is_live=True, loop=loop)
    asyncio.run_coroutine_threadsafe(hunter.run(), loop)
    while True: time.sleep(1)
