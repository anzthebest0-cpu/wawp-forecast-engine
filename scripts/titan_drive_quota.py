"""Conservative per-run Drive pacing. No credentials or persistence."""
import random
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

class QuotaDeferred(ValueError):
    """Defer the archive without attempting further Drive operations."""

def retry_after(value, now=None):
    if not value:return 0
    try:
        return max(0,float(int(value)))
    except (ValueError,TypeError):
        try:
            d=parsedate_to_datetime(value)
            if d.tzinfo is None:return 0
            return max(0,(d-(now or datetime.now(timezone.utc))).total_seconds())
        except (ValueError,TypeError,OverflowError):return 0

class QuotaPacer:
    def __init__(self,clock=time.monotonic,sleep=time.sleep,jitter=None):
        self.clock=clock;self.sleep=sleep;self.jitter=jitter or (lambda:random.uniform(0,3))
        self.interval=15;self.last=None;self.not_before=0
        self.consecutive=0;self.rate_limits=0;self.calls=0
    def pace(self):
        now=self.clock()
        due=max(self.not_before, self.last+self.interval if self.last is not None else now)
        if due>now:self.sleep(due-now)
        self.last=self.clock();self.calls+=1
    def observe(self,status,reasons,header=None):
        limited=status==429 or status==403 and bool(set(reasons)&{"rateLimitExceeded","userRateLimitExceeded"})
        if limited:
            self.rate_limits+=1;self.consecutive+=1
            self.interval=min(120,max(30,self.interval*2))
            delay=retry_after(header)
            if self.consecutive>=4 or delay>300:
                raise QuotaDeferred("Drive quota circuit open; preserve source and retry later")
            self.not_before=max(self.not_before,self.clock()+max(delay,self.interval)+self.jitter())
        elif 200<=status<300 or status==308:
            self.consecutive=0
        # Keep the learned interval for the remainder of the run.
    def report(self):
        return {"drive_api_calls":self.calls,"rate_limit_responses":self.rate_limits,"minimum_spacing_seconds":self.interval}

# Best-effort priority for operational point guidance. No shared GitHub
# concurrency group: doing so could replace a pending point refresh.
def operational_busy(api):
    for workflow in ("wawp_model_only_refresh.yml","wawp_shadow_research.yml"):
        for state in ("queued","in_progress","requested","waiting","pending"):
            r=api("actions/workflows/"+workflow+"/runs?branch=main&exclude_pull_requests=true&per_page=1&status="+state)
            count=r["total_count"]
            if type(count) is not int or count<0:raise ValueError("Invalid workflow count")
            if count:return {"workflow":workflow,"state":state}
    return None
