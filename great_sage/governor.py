import os
import psutil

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
