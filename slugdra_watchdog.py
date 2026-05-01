import os
import asyncio
import httpx
import time
import logging
from dotenv import load_dotenv

# Local Modular Import
from slugdra_clock import TimeTruth

# Setup Logging
logger = logging.getLogger("SlugdraWatchdog")
logger.setLevel(logging.INFO)
formatter = logging.Formatter('%(asctime)s - [WATCHDOG] - %(message)s')

ch = logging.StreamHandler()
ch.setFormatter(formatter)
logger.addHandler(ch)

os.makedirs(r'C:\KAI\logs', exist_ok=True)
fh = logging.FileHandler(r'C:\KAI\logs\slugdra_watchdog.log')
fh.setFormatter(formatter)
logger.addHandler(fh)

load_dotenv(r'C:\KAI\slugdra\.env')
USERNAME = os.getenv("PROJECT_X_USERNAME")
API_KEY = os.getenv("PROJECT_X_API_KEY")
ACCOUNT_ID = os.getenv("PROJECT_X_ACCOUNT_ID")
BASE_URL = "https://api.topstepx.com"

class SlugdraWatchdog:
    def __init__(self, risk_limit=-600.0, profit_cap=1300.0):
        self.risk_limit = risk_limit
        self.profit_cap = profit_cap
        self.headers = {}
        self.active = True
        self.tt = TimeTruth()

    async def auth(self):
        async with httpx.AsyncClient() as client:
            resp = await client.post(f"{BASE_URL}/api/Auth/loginKey", json={"userName": USERNAME, "apiKey": API_KEY})
            token = resp.json().get("token")
            self.headers = {"Authorization": f"Bearer {token}"}
            logger.info("Watchdog Authenticated.")

    async def flatten_all(self, reason):
        logger.critical(f"EMERGENCY FLATTEN: {reason}")
        async with httpx.AsyncClient(headers=self.headers, timeout=10.0) as client:
            resp = await client.post(f"{BASE_URL}/api/Position/searchOpen", json={"accountId": int(ACCOUNT_ID)})
            if resp.status_code == 200:
                positions = resp.json()
                if isinstance(positions, list):
                    for p in positions:
                        symbol = p.get("contractId")
                        logger.warning(f"Closing {symbol}...")
                        await client.post(f"{BASE_URL}/api/Position/closeContract", 
                                         json={"accountId": int(ACCOUNT_ID), "contractId": symbol})
        
        logger.critical("Killing local python processes...")
        os.system("taskkill /F /IM python.exe") 

    async def monitor(self):
        await self.auth()
        logger.info(f"Slugdra Watchdog ACTIVE. Risk: ${self.risk_limit} | Cap: ${self.profit_cap}")
        
        while self.active:
            try:
                # 1. TIME TRUTH CHECK
                is_locked, reason = self.tt.is_no_fly_zone()
                if reason == "EOD MAINTENANCE ZONE":
                    await self.flatten_all("EOD MANDATE (15:10 CT)")
                    self.active = False
                    break
                
                # 2. EQUITY CHECK
                async with httpx.AsyncClient(headers=self.headers, timeout=5.0) as client:
                    resp = await client.post(f"{BASE_URL}/api/Account/search", json={"accountId": int(ACCOUNT_ID)})
                    if resp.status_code == 200:
                        accounts = resp.json().get("accounts", [])
                        for acc in accounts:
                            if str(acc["id"]) == str(ACCOUNT_ID):
                                total_equity = float(acc.get("realizedPnL", 0.0)) + float(acc.get("unrealizedPnL", 0.0))
                                
                                if total_equity <= self.risk_limit:
                                    await self.flatten_all(f"RISK LIMIT BREACHED: ${total_equity:.2f}")
                                    self.active = False
                                    break
                                    
                                if total_equity >= self.profit_cap:
                                    await self.flatten_all(f"PROFIT CAP REACHED: ${total_equity:.2f}")
                                    self.active = False
                                    break
            except Exception as e:
                logger.error(f"Watchdog error: {e}")
                
            await asyncio.sleep(1.0)

if __name__ == "__main__":
    dog = SlugdraWatchdog()
    asyncio.run(dog.monitor())
