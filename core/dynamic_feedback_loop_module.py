import json
import logging
import threading
import time
from pathlib import Path
import psutil

logger = logging.getLogger("AntigravityAgent.FeedbackLoop")

DEFAULT_THRESHOLDS = {
    "service_log_id": {"error_threshold_increase": 5},
    "service_logs_dir_id": {"file_count_increase": 2},
}

class DynamicFeedbackLoopModule:
    def __init__(self, global_observable_config: dict[str, Path]):
        self.global_observable_config = global_observable_config
        self.running = False
        self.thread = None
        self.calibrated_thresholds_file = Path("calibrated_thresholds.json")
        self.entropy_baselines_file = Path("entropy_baselines.json")
        self.current_thresholds = {
            "service_log_id": {"error_threshold_increase": 5},
            "service_logs_dir_id": {"file_count_increase": 2},
        }
        self.last_net_io = psutil.net_io_counters()
        self.last_net_time = time.time()
        self.net_speed_in = 0.0
        self.net_speed_out = 0.0

    def start(self):
        self.running = True
        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()
        logger.info("DynamicFeedbackLoop: Started.")

    def stop(self):
        self.running = False
        if self.thread:
            self.thread.join(timeout=2.0)
        logger.info("DynamicFeedbackLoop: Stopped.")

    def get_calibrated_thresholds(self):
        return self.current_thresholds

    def _run_loop(self):
        while self.running:
            try:
                cpu_load = psutil.cpu_percent(interval=1.0)
                mem_usage = psutil.virtual_memory().percent
                
                # Calculate network bandwidth speed in real-time
                net_io = psutil.net_io_counters()
                net_time = time.time()
                dt = net_time - self.last_net_time
                if dt > 0:
                    self.net_speed_in = (net_io.bytes_recv - self.last_net_io.bytes_recv) / 1024.0 / dt  # KB/s
                    self.net_speed_out = (net_io.bytes_sent - self.last_net_io.bytes_sent) / 1024.0 / dt # KB/s
                self.last_net_io = net_io
                self.last_net_time = net_time
                
                # Linear Equation Calibration: factor in CPU, Memory, and Network load dynamically
                # Base scale is 1.0. Scale factors increase linearly with resource utilization.
                # Net utilization is scaled relative to a nominal 10MB/s (10240 KB/s) threshold.
                net_load_factor = min(1.0, (self.net_speed_in + self.net_speed_out) / 10240.0)
                scale_factor = 1.0 + (cpu_load / 100.0) * 1.5 + (mem_usage / 100.0) * 1.5 + net_load_factor * 1.0
                scale_factor = max(1.0, min(5.0, scale_factor))
                
                calibrated = {}
                for observable_id in self.global_observable_config.keys():
                    defaults = DEFAULT_THRESHOLDS.get(observable_id, {})
                    if defaults:
                        calibrated[observable_id] = {}
                        for threshold_name, val in defaults.items():
                            calibrated[observable_id][threshold_name] = int(val * scale_factor)
                
                self.current_thresholds = calibrated
                self._save_state(cpu_load, mem_usage)
                
            except Exception as e:
                logger.error(f"Error in dynamic feedback loop: {e}")
            time.sleep(2.0)

    def _save_state(self, cpu_load, mem_usage):
        try:
            with open(self.calibrated_thresholds_file, 'w') as f:
                json.dump(self.current_thresholds, f, indent=2)
            
            with open(self.entropy_baselines_file, 'w') as f:
                json.dump({
                    "cpu_percent": cpu_load,
                    "memory_percent": mem_usage,
                    "net_speed_in": self.net_speed_in,
                    "net_speed_out": self.net_speed_out,
                    "last_updated": time.time()
                }, f, indent=2)
        except Exception as e:
            logger.error(f"Error saving feedback loop states: {e}")
stream = None
