import json
import logging
import time
from pathlib import Path

logger = logging.getLogger("AntigravityAgent.ResponseOrchestrator")

class AgentStatusManager:
    def __init__(self, status_file_path: Path):
        self.status_file_path = status_file_path
        self.active_anomalies = []
        self.agent_health = "nominal"
        self.update_status(self.active_anomalies, self.agent_health)

    def update_status(self, active_anomalies, health="nominal"):
        self.active_anomalies = active_anomalies
        self.agent_health = health
        status_data = {
            "agent_health": self.agent_health,
            "last_update": time.time(),
            "active_anomalies": self.active_anomalies
        }
        try:
            with open(self.status_file_path, 'w') as f:
                json.dump(status_data, f, indent=2)
        except Exception as e:
            logger.error(f"Error saving agent status file: {e}")

class ResponseOrchestratorModule:
    def __init__(self, global_observable_config: dict[str, Path], agent_status_manager: AgentStatusManager):
        self.global_observable_config = global_observable_config
        self.status_manager = agent_status_manager
        self.active_anomalies = []
        self.mitigation_history = {}

    def process_anomaly(self, anomaly_details):
        observable_id = anomaly_details["observable_id"]
        
        # Check if the anomaly is being resolved
        if anomaly_details.get("resolved"):
            was_active = any(a["observable_id"] == observable_id for a in self.active_anomalies)
            self.active_anomalies = [a for a in self.active_anomalies if a["observable_id"] != observable_id]
            # Only log/update when there was actually something to resolve -
            # otherwise every healthy cycle for every check logs a pointless
            # "resolved" line forever, which is most of the churn that fills
            # up working_memory.txt.
            if was_active:
                self._update_health_status()
                logger.info(f"Anomaly resolved for {observable_id}. Status updated.")
            return

        # Check mitigation backoff
        if observable_id in ["localtunnel_status_id", "service_log_id"]:
            now = time.time()
            history = self.mitigation_history.get(observable_id, {"last_attempt_time": 0, "backoff_duration": 30})
            elapsed = now - history["last_attempt_time"]
            if elapsed < history["backoff_duration"]:
                wait_remaining = int(history["backoff_duration"] - elapsed)
                logger.warning(f"Mitigation backoff active for {observable_id}. Skipping recovery. Retrying in {wait_remaining}s (Current interval: {history['backoff_duration']}s).")
                self._sync_anomaly_list(observable_id, anomaly_details, is_mitigated=False)
                return

        # Trigger response logic
        is_mitigated = False
        if observable_id == "malware_exe_id":
            logger.critical(f"MALWARE DETECTED on path {self.global_observable_config[observable_id]}! Initiating kill chain.")
            try:
                path = self.global_observable_config[observable_id]
                if path.exists():
                    path.unlink()
                    logger.info(f"Kill chain: Deleted threat file {path}")
                is_mitigated = True
            except Exception as e:
                logger.error(f"Failed to delete malware file during kill chain: {e}")
                
        elif observable_id == "config_file_id":
            logger.warning(f"Config drift detected on {self.global_observable_config[observable_id]}! Starting sandboxed inspection.")
            
        elif observable_id == "localtunnel_status_id":
            logger.warning("Localtunnel status anomaly detected! Initiating auto-restart mitigation...")
            history = self.mitigation_history.get(observable_id, {"last_attempt_time": 0, "backoff_duration": 30})
            history["last_attempt_time"] = time.time()
            try:
                import subprocess
                res = subprocess.run(["systemctl", "--user", "restart", "agent-web-server.service"], capture_output=True, text=True)
                if res.returncode == 0:
                    logger.info("Successfully restarted agent-web-server.service.")
                    is_mitigated = True
                    history["backoff_duration"] = 30  # reset on success
                    
                    # Log Truncation Hook
                    try:
                        log_path = self.global_observable_config.get("service_log_id")
                        if log_path and log_path.exists():
                            with open(log_path, 'w') as f:
                                f.truncate(0)
                            logger.info(f"Log Truncation Hook: Successfully zeroed log file {log_path}")
                    except Exception as le:
                        logger.error(f"Log Truncation Hook failed: {le}")
                else:
                    logger.error(f"Failed to restart agent-web-server.service: {res.stderr}")
                    history["backoff_duration"] = min(300, history["backoff_duration"] * 2)
            except Exception as e:
                logger.error(f"Error during localtunnel service restart: {e}")
                history["backoff_duration"] = min(300, history["backoff_duration"] * 2)
            self.mitigation_history[observable_id] = history
            
        else:
            logger.info(f"Anomaly processed for {observable_id}: Logged actions.")

        self._sync_anomaly_list(observable_id, anomaly_details, is_mitigated)

    def _sync_anomaly_list(self, observable_id, anomaly_details, is_mitigated):
        if is_mitigated:
            self.active_anomalies = [a for a in self.active_anomalies if a["observable_id"] != observable_id]
        else:
            exists = False
            for a in self.active_anomalies:
                if a["observable_id"] == observable_id:
                    a.update(anomaly_details)
                    exists = True
                    break
            if not exists:
                self.active_anomalies.append(anomaly_details)
        self._update_health_status()

    def _update_health_status(self):
        # Determine health state
        health = "nominal"
        if any(a["severity"] == "critical" for a in self.active_anomalies):
            health = "compromised"
        elif any(a["severity"] in ["high", "medium"] for a in self.active_anomalies):
            health = "warning"

        self.status_manager.update_status(self.active_anomalies, health)
