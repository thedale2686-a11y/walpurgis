import time
import threading
import logging
from pathlib import Path
import json

# Import all agent modules
from snoop_module import SnoopModule
from historian_module import HistorianModule
from anomaly_detector_module import AnomalyDetectorModule
from response_orchestrator_module import ResponseOrchestratorModule, AgentStatusManager
from dynamic_feedback_loop_module import DynamicFeedbackLoopModule

# --- Global Configuration (Single Source of Truth) ---
GLOBAL_OBSERVABLE_CONFIG = {
    "service_log_id": Path("/home/dale/.agy/core/my_service_logs/service.log"),
    "malware_exe_id": Path("/home/dale/.agy/core/mock_malware.exe"),
    "service_logs_dir_id": Path("/home/dale/.agy/core/my_service_logs/"),
    "config_file_id": Path("/home/dale/.agy/core/another_config.conf"),
    "localtunnel_status_id": Path("/home/dale/Desktop/agent_tunnel_url.txt"),
}

AGENT_STATUS_LOG_PATH = Path("/home/dale/.agy/core/agent_status.json")
WORKING_MEMORY_PATH = Path("/home/dale/.agy/core/working_memory.txt")
LONG_TERM_MEMORY_PATH = Path("/home/dale/.agy/core/long_term_memory.txt")

# Working memory size cap: every module logs through the same handler below,
# so capping it here (rather than at each call site) covers every writer.
WORKING_MEMORY_MAX_BYTES = 200 * 1024   # truncate once the file exceeds this
WORKING_MEMORY_KEEP_BYTES = 100 * 1024  # ...keeping this many most-recent bytes


class CappedFileHandler(logging.FileHandler):
    """FileHandler that keeps its target file from growing unbounded.
    After every write, if the file exceeds WORKING_MEMORY_MAX_BYTES it's
    truncated down to the most recent WORKING_MEMORY_KEEP_BYTES, cut at a
    line boundary so no partial line is kept."""

    def emit(self, record):
        super().emit(record)
        try:
            self._enforce_cap()
        except Exception:
            logging.getLogger("AntigravityAgent").error(
                "CappedFileHandler: failed to enforce size cap", exc_info=True
            )

    def _enforce_cap(self):
        path = Path(self.baseFilename)
        if not path.exists():
            return
        size = path.stat().st_size
        if size <= WORKING_MEMORY_MAX_BYTES:
            return

        with open(path, 'rb') as f:
            f.seek(max(0, size - WORKING_MEMORY_KEEP_BYTES))
            tail = f.read()
        # Cut at the first newline so we don't keep a partial log line.
        newline_idx = tail.find(b'\n')
        if newline_idx != -1:
            tail = tail[newline_idx + 1:]

        header = (
            f"# --- working_memory.txt truncated: exceeded "
            f"{WORKING_MEMORY_MAX_BYTES // 1024}KB, kept most recent "
            f"~{WORKING_MEMORY_KEEP_BYTES // 1024}KB ---\n"
        ).encode()

        if self.stream:
            self.stream.close()
        with open(path, 'wb') as f:
            f.write(header)
            f.write(tail)
        self.stream = self._open()


# --- Logging Setup (Unified) ---
logging.basicConfig(level=logging.INFO,
                    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
                    datefmt='%Y-%m-%d %H:%M:%S')
logger = logging.getLogger("AntigravityAgent")

# Attach capped FileHandler for Working Memory (see CappedFileHandler above)
working_handler = CappedFileHandler(WORKING_MEMORY_PATH, mode='a')
working_handler.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
logger.addHandler(working_handler)

class AgentRunner:
    def __init__(self):
        logger.info("AgentRunner: Initializing Core Orchestration.")

        # Initialize Long Term Memory if it doesn't exist
        if not LONG_TERM_MEMORY_PATH.exists():
            LONG_TERM_MEMORY_PATH.write_text(
                "# PHOENIX PROTOCOL v2.0 - LONG TERM MEMORY REGISTRY\n"
                "- Rule 1: Always scale anomaly thresholds dynamically based on CPU/Mem/Net load variables.\n"
                "- Rule 2: Enforce mitigation retry backoffs (30s -> 60s -> 120s -> 300s) on system failures.\n"
                "- Rule 3: Ensure missing paths resolve to secure state signature '0' (ABSENT) to trigger healthy status.\n"
            )

        # 1. DynamicFeedbackLoop (Entropy Sensor & Threshold Adjuster)
        self.dynamic_feedback_loop = DynamicFeedbackLoopModule(GLOBAL_OBSERVABLE_CONFIG)

        # 2. AgentStatusManager (for Response Orchestrator and CLI display)
        self.agent_status_manager = AgentStatusManager(AGENT_STATUS_LOG_PATH)

        # 3. ResponseOrchestrator (The Enforcer)
        self.response_orchestrator = ResponseOrchestratorModule(GLOBAL_OBSERVABLE_CONFIG, self.agent_status_manager)

        # 4. AnomalyDetector (The Brains)
        self.anomaly_detector = AnomalyDetectorModule(
            global_observable_config=GLOBAL_OBSERVABLE_CONFIG,
            get_baseline_callback=None,
            get_current_thresholds_callback=self.dynamic_feedback_loop.get_calibrated_thresholds,
            dispatch_anomaly_callback=self.response_orchestrator.process_anomaly
        )

        # 5. Historian (Data Collector & Baseline Manager)
        self.historian = HistorianModule(GLOBAL_OBSERVABLE_CONFIG, self.anomaly_detector.process_metrics)
        self.anomaly_detector.get_baseline = self.historian.get_baseline

        # 6. Snoop (Event Source & Watcher)
        self.snoop = SnoopModule(list(GLOBAL_OBSERVABLE_CONFIG.values()), self.historian.process_event)

        logger.info("AgentRunner: Core Orchestration initialized and modules linked.")

    def start(self):
        logger.info("AgentRunner: Starting all agent modules.")
        self.dynamic_feedback_loop.start()
        self.snoop.start()
        
        # Start background check thread for localtunnel
        self.tunnel_check_thread = threading.Thread(target=self._tunnel_monitor_loop, daemon=True)
        self.tunnel_check_thread.start()
        
        logger.info("AgentRunner: All agent modules started. Antigravity Agent is active.")

    def _tunnel_monitor_loop(self):
        logger.info("AgentRunner: Localtunnel check loop started.")
        while True:
            time.sleep(300)  # Check every 5 minutes (was 30s — too aggressive)
            try:
                self.historian.process_event("/home/dale/Desktop/agent_tunnel_url.txt")
            except Exception as e:
                logger.error(f"Error in tunnel monitor loop: {e}")
            # Working memory size capping now lives in CappedFileHandler
            # (see top of file) so it applies to every writer, not just this
            # loop, and keeps recent tail content instead of discarding it.

    def stop(self):
        logger.info("AgentRunner: Stopping all agent modules.")
        self.snoop.stop()
        self.dynamic_feedback_loop.stop()
        logger.info("AgentRunner: All Antigravity Agent modules stopped.")

if __name__ == "__main__":
    # Ensure monitored directory exists
    GLOBAL_OBSERVABLE_CONFIG["service_logs_dir_id"].mkdir(exist_ok=True, parents=True)

    # Initialize dummy files if they don't exist
    if not GLOBAL_OBSERVABLE_CONFIG["service_log_id"].exists():
        GLOBAL_OBSERVABLE_CONFIG["service_log_id"].write_text("INFO: Service started.\nWARN: Low disk space.\n")
    if not GLOBAL_OBSERVABLE_CONFIG["malware_exe_id"].exists():
        GLOBAL_OBSERVABLE_CONFIG["malware_exe_id"].write_text("Binary content simulation for malware (initial).\n")
    if not GLOBAL_OBSERVABLE_CONFIG["config_file_id"].exists():
        GLOBAL_OBSERVABLE_CONFIG["config_file_id"].write_text("config_key=initial_value\n")

    # Clean up old state files for fresh calibration on startup
    Path("historian_baselines.json").unlink(missing_ok=True)
    Path("calibrated_thresholds.json").unlink(missing_ok=True)
    Path("entropy_baselines.json").unlink(missing_ok=True)
    AGENT_STATUS_LOG_PATH.unlink(missing_ok=True)

    agent = AgentRunner()
    agent.start()

    try:
        print("\n--- Antigravity Agent is live ---")
        print("Agent is monitoring:")
        for obs_id, path_obj in GLOBAL_OBSERVABLE_CONFIG.items():
            print(f"- {path_obj} (ID: {obs_id})")
        print("\nPress Ctrl+C to stop the agent.")
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopping agent...")
        agent.stop()
        print("Agent stopped.")
