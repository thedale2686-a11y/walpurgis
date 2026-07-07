import logging
import time
from pathlib import Path

from check_circuit_breaker import CheckCircuitBreaker

logger = logging.getLogger("AntigravityAgent.AnomalyDetector")

class AnomalyDetectorModule:
    def __init__(self, global_observable_config: dict[str, Path], get_baseline_callback, get_current_thresholds_callback, dispatch_anomaly_callback):
        self.global_observable_config = global_observable_config
        self.get_baseline = get_baseline_callback
        self.get_current_thresholds = get_current_thresholds_callback
        self.dispatch_anomaly = dispatch_anomaly_callback
        # General "stale check" circuit breaker: after repeated consecutive
        # anomalies on the same observable_id, stop re-alerting/re-dispatching
        # until it succeeds again. See check_circuit_breaker.py.
        self.breaker = CheckCircuitBreaker()

    def process_metrics(self, metrics):
        observable_id = metrics["observable_id"]
        current_val = metrics["current_value"]
        baseline_val = metrics["baseline_value"]
        
        # Get dynamic thresholds
        thresholds = self.get_current_thresholds()
        
        anomaly_detected = False
        severity = "info"
        description = ""
        suggested_actions = []

        if observable_id == "malware_exe_id":
            if current_val != baseline_val:
                anomaly_detected = True
                severity = "critical"
                description = f"Critical threat: Monitored threat file integrity changed from {baseline_val} to {current_val}."
                suggested_actions = ["Kill active processes related to malware.", "Delete the mock_malware.exe file immediately."]

        elif observable_id == "config_file_id":
            if current_val != baseline_val:
                anomaly_detected = True
                severity = "medium"
                description = f"Configuration modified: hash changed from {baseline_val} to {current_val}."
                suggested_actions = ["Run configuration validation check.", "Audit system config drift in sandbox."]

        elif observable_id == "service_log_id":
            allowed_error_increase = thresholds.get("service_log_id", {}).get("error_threshold_increase", 5)
            if isinstance(current_val, int) and isinstance(baseline_val, int):
                increase = current_val - baseline_val
                if increase > allowed_error_increase:
                    anomaly_detected = True
                    severity = "high"
                    description = f"Log anomaly detected: error count increased by {increase} (threshold is {allowed_error_increase})."
                    suggested_actions = ["Check service status and restart if needed.", "Inspect log file for stack traces."]

        elif observable_id == "service_logs_dir_id":
            allowed_file_increase = thresholds.get("service_logs_dir_id", {}).get("file_count_increase", 2)
            if isinstance(current_val, int) and isinstance(baseline_val, int):
                increase = current_val - baseline_val
                if increase > allowed_file_increase:
                    anomaly_detected = True
                    severity = "low"
                    description = f"Service log directory spamming: file count increased by {increase} (threshold is {allowed_file_increase})."
                    suggested_actions = ["Purge older files in my_service_logs/.", "Check for logging loop anomalies."]
                    
        elif observable_id == "localtunnel_status_id":
            if current_val == 0:
                anomaly_detected = True
                severity = "high"
                description = "Localtunnel public gateway is unreachable or returned 503."
                suggested_actions = ["Restart agent-web-server.service to refresh tunnel."]

        if anomaly_detected:
            if self.breaker.record_failure(observable_id):
                # Stale: the breaker already logged its one "marked stale"
                # line (on this cycle or an earlier one). Don't keep
                # re-alerting or re-dispatching mitigation for a check
                # that's been failing the same way over and over - that's
                # exactly the alert/resolve churn this breaker exists to stop.
                return

            # Generate environment snapshot
            snapshot = self._create_snapshot(observable_id)
            anomaly_details = {
                "observable_id": observable_id,
                "anomaly_type": "drift" if severity != "critical" else "malware",
                "severity": severity,
                "description": description,
                "suggested_actions": suggested_actions,
                "current_value": current_val,
                "baseline_value": baseline_val,
                "timestamp": time.time(),
                "environment_snapshot": snapshot
            }
            logger.warning(f"Anomaly detected! Observable: {observable_id}, Severity: {severity}")
            self.dispatch_anomaly(anomaly_details)
        else:
            self.breaker.record_success(observable_id)
            self.dispatch_anomaly({
                "observable_id": observable_id,
                "resolved": True
            })

    def _create_snapshot(self, observable_id):
        import psutil
        import os
        from pathlib import Path
        
        snapshot = {
            "system_metrics": {
                "cpu_percent": psutil.cpu_percent(),
                "virtual_memory": psutil.virtual_memory()._asdict(),
                "net_io": psutil.net_io_counters()._asdict()
            },
            "path_dependencies": {k: str(v) for k, v in self.global_observable_config.items()},
            "configs": {},
            "workspace_skeleton": []
        }
        
        # Read monitored config content if it's text
        for obs_key, path in self.global_observable_config.items():
            if path.exists() and path.is_file() and path.suffix in [".conf", ".log", ".txt", ".json"]:
                try:
                    # Limit to first 10 lines to avoid bloat
                    with open(path, 'r', errors='ignore') as f:
                        lines = [f.readline().strip() for _ in range(10)]
                    snapshot["configs"][obs_key] = lines
                except Exception as e:
                    snapshot["configs"][obs_key] = f"Error reading: {e}"
                    
        # Grab skeleton map of the core directory
        core_dir = Path("/home/dale/.agy/core")
        if core_dir.exists():
            for p in core_dir.iterdir():
                if p.is_file():
                    snapshot["workspace_skeleton"].append({
                        "filename": p.name,
                        "size": p.stat().st_size,
                        "mtime": p.stat().st_mtime
                    })
        return snapshot
