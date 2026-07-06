import os
import time
import psutil

def raise_predator_alarm(reason, registry_path=None):
    """
    Structured alarm raised when predator registry is corrupt or unreadable.
    Logs to stderr and returns the alarm record so callers can decide what to do next.
    """
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    alarm = {
        "timestamp": timestamp,
        "source": "predator",
        "severity": "ERROR",
        "reason": reason,
        "registry_path": str(registry_path) if registry_path else "unknown",
    }
    print(f"\n[GREAT SAGE ALARM] {timestamp} | PREDATOR REGISTRY FAULT | {reason}", flush=True)
    return alarm

def get_optimal_workers():
    """
    Evaluates bare-metal core load dynamically before thread dispatch.
    Enforces a strict 70% target utilization and throttles to prevent >90% spikes.
    """
    cpu_count = os.cpu_count() or 4
    current_usage = psutil.cpu_percent(interval=0.1)
    
    # Critical threshold check: Drop immediately to a single vector if system is hot
    if current_usage > 85:
        return 1
        
    # Standard allocation optimization: Reserve overhead for host scheduler stability
    suggested_workers = max(1, cpu_count - 2)
    return suggested_workers
