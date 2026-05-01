import os
import asyncio
import httpx
from datetime import datetime, timedelta
from dotenv import load_dotenv

load_dotenv(r'C:\KAI\.env')
USERNAME = os.getenv("PROJECT_X_USERNAME")
API_KEY = os.getenv("PROJECT_X_API_KEY")
ACCOUNT_ID = os.getenv("PROJECT_X_ACCOUNT_ID")

async def check_orders():
    base_url = "https://api.topstepx.com"
    # ISO 8601 timestamp for 24 hours ago
    start_time = (datetime.utcnow() - timedelta(days=1)).isoformat() + "Z"
    
    async with httpx.AsyncClient() as client:
        resp = await client.post(f"{base_url}/api/Auth/loginKey", json={"userName": USERNAME, "apiKey": API_KEY})
        token = resp.json().get("token")
        headers = {"Authorization": f"Bearer {token}"}
        
        print("--- RECENT ORDERS ---")
        # The API error said 'request' field is required. TopstepX often wraps payloads in a 'request' key.
        payload = {
            "request": {
                "accountId": int(ACCOUNT_ID),
                "startTimestamp": start_time
            }
        }
        resp = await client.post(f"{base_url}/api/Order/search", json=payload, headers=headers)
        if resp.status_code == 200:
            orders = resp.json()
            if isinstance(orders, list):
                for o in orders[-10:]:
                    print(f"ID: {o.get('id')} | Symbol: {o.get('contractId')} | Side: {o.get('side')} | Qty: {o.get('size')} | Status: {o.get('status')} | Tag: {o.get('customTag')}")
            else:
                print(f"Unexpected response format: {orders}")
        else:
            print(f"Failed: {resp.text}")

if __name__ == "__main__":
    asyncio.run(check_orders())
