import os
import asyncio
import httpx
from dotenv import load_dotenv

load_dotenv(r'C:\KAI\.env')
USERNAME = os.getenv("PROJECT_X_USERNAME")
API_KEY = os.getenv("PROJECT_X_API_KEY")
ACCOUNT_ID = os.getenv("PROJECT_X_ACCOUNT_ID")

async def check():
    base_url = "https://api.topstepx.com"
    async with httpx.AsyncClient() as client:
        resp = await client.post(f"{base_url}/api/Auth/loginKey", json={"userName": USERNAME, "apiKey": API_KEY})
        token = resp.json().get("token")
        headers = {"Authorization": f"Bearer {token}"}
        
        print("--- ACCOUNT STATUS ---")
        resp = await client.post(f"{base_url}/api/Account/search", json={"accountId": int(ACCOUNT_ID)}, headers=headers)
        accounts = resp.json().get("accounts", [])
        for acc in accounts:
            if str(acc["id"]) == str(ACCOUNT_ID):
                print(f"Balance: ${acc.get('balance', 0)}")
                print(f"Realized PnL: ${acc.get('realizedPnL', 0)}")
                print(f"Unrealized PnL: ${acc.get('unrealizedPnL', 0)}")
                
        print("\n--- OPEN POSITIONS ---")
        resp = await client.post(f"{base_url}/api/Position/searchOpen", json={"accountId": int(ACCOUNT_ID)}, headers=headers)
        positions = resp.json()
        if isinstance(positions, list) and positions:
            for p in positions:
                print(f"Symbol: {p.get('contractId')} | NetPos: {p.get('netPos')} | PnL: ${p.get('unrealizedPnL', 0)}")
        else:
            print("No open positions (FLAT).")

if __name__ == "__main__":
    asyncio.run(check())
