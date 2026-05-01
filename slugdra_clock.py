import ntplib
import logging
from datetime import datetime, time
import pytz
from time import ctime

logger = logging.getLogger("TimeTruth")

class TimeTruth:
    """
    Ensures the system operates on 'Exchange Time Truth' (Central Time) 
    using Stratum-1 NTP synchronization and proper timezone awareness.
    """
    def __init__(self, tz_name="America/Chicago"):
        self.tz = pytz.timezone(tz_name)
        self.offset = 0.0
        self.sync()

    def sync(self):
        """Syncs local clock offset with pool.ntp.org, falling back to HTTP WorldTimeAPI."""
        try:
            client = ntplib.NTPClient()
            response = client.request('pool.ntp.org', version=3, timeout=2)
            self.offset = response.offset
            logger.info(f"🕰️ NTP Sync Successful. Local Offset: {self.offset:.4f}s")
            return
        except Exception as e:
            logger.warning(f"⚠️ NTP Sync Failed: {e}. Attempting HTTP Fallback...")
            
        try:
            import httpx
            # Use a synchronous request for the initial sync to block until we have time truth
            resp = httpx.get("http://worldtimeapi.org/api/timezone/America/Chicago", timeout=5.0)
            if resp.status_code == 200:
                data = resp.json()
                server_time = datetime.fromisoformat(data['datetime'])
                local_time = datetime.now(self.tz)
                self.offset = (server_time - local_time).total_seconds()
                logger.info(f"🕰️ HTTP Time Sync Successful. Local Offset: {self.offset:.4f}s")
                return
        except Exception as e:
            logger.error(f"❌ HTTP Time Sync Failed: {e}. Defaulting to Local System Clock.")
        
        self.offset = 0.0

    def get_now(self):
        """Returns the current timezone-aware datetime, adjusted by NTP offset."""
        timestamp = datetime.now().timestamp() + self.offset
        return datetime.fromtimestamp(timestamp, self.tz)

    def is_no_fly_zone(self):
        """
        Determines if trading is prohibited based on Chicago Exchange Hours:
        1. NY Open Blackout: 08:30 - 09:00 AM CT (High Volatility)
        2. EOD Mandatory Flatten: 15:10 - 16:00 PM CT (Market Maintenance)
        3. Weekend Lockdown: Friday 16:00 to Sunday 17:00 PM CT
        """
        now = self.get_now()
        current_time = now.time()
        weekday = now.weekday() # Monday=0, Sunday=6

        # 1. Weekend Check (Friday 16:00 -> Sunday 17:00)
        if (weekday == 4 and current_time >= time(16, 0)) or \
           (weekday == 5) or \
           (weekday == 6 and current_time < time(17, 0)):
            return True, "WEEKEND LOCKDOWN"

        # 2. NY Open Blackout (08:30 - 09:00)
        if time(8, 30) <= current_time <= time(9, 0):
            return True, "NY OPEN BLACKOUT"

        # 3. Daily EOD Maintenance (15:10 - 17:00)
        # Note: Market is closed 16:00-17:00, but we flatten at 15:10 for safety.
        if time(15, 10) <= current_time <= time(17, 0):
            return True, "EOD MAINTENANCE ZONE"

        return False, "CLEAR TO STRIKE"

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    tt = TimeTruth()
    is_locked, reason = tt.is_no_fly_zone()
    print(f"Time: {tt.get_now().strftime('%H:%M:%S %Z')} | Status: {'LOCKED' if is_locked else 'CLEAR'} | Reason: {reason}")
