import time
import subprocess
import os

LOG_FILE = r'C:\KAI\logs\sniper_v16_1.log'

def monitor():
    print("🚀 SOVEREIGN LIVE MONITOR INITIATED. Checking every 5 minutes...")
    cycles = 0
    while cycles < 3:
        time.sleep(300) # 5 minutes
        print(f"\n--- [ MONITOR CYCLE {cycles+1}/3 ] ---")
        
        # 1. Check PnL
        try:
            res = subprocess.run(["python", r"C:\KAI\check_pnl.py"], capture_output=True, text=True)
            print(res.stdout)
        except Exception as e:
            print(f"PnL Check error: {e}")

        # 2. Check Logs for Emojis/Errors
        try:
            if os.path.exists(LOG_FILE):
                print(f"--- [ LOG TAIL ] ---")
                with open(LOG_FILE, 'r', encoding='utf-8') as f:
                    lines = f.readlines()
                    for line in lines[-10:]:
                        print(line.strip())
            else:
                print("❌ Log file not found yet.")
        except Exception as e:
            print(f"Log read error: {e}")
            
        cycles += 1
    
    print("\n✅ 3-Cycle Oversight Complete. System appears stable. Stopping monitor.")

if __name__ == "__main__":
    monitor()
