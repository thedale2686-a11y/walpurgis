import hashlib
import json
import logging
from pathlib import Path

from check_circuit_breaker import CheckCircuitBreaker

logger = logging.getLogger("AntigravityAgent.Historian")

class HistorianModule:
    def __init__(self, global_observable_config: dict[str, Path], dispatch_metrics_callback):
        self.id_to_path = global_observable_config
        self.dispatch_metrics_callback = dispatch_metrics_callback
        # Read-only peek at the shared circuit breaker (AnomalyDetectorModule
        # owns recording failures/successes into it). Once a check is
        # flagged stale there, stop emitting its noisy per-attempt
        # warning/error lines here too - just keep probing quietly so a
        # real recovery still clears the flag.
        self.breaker = CheckCircuitBreaker()
        self.baseline_file = Path("historian_baselines.json")
        self.baselines = self._load_baselines()
        self.log_offsets = {}
        self._update_reverse_map()
        self._establish_initial_baselines()

    def _update_reverse_map(self):
        self.path_to_id_map = {}
        for id, p in self.id_to_path.items():
            try:
                self.path_to_id_map[p.resolve()] = id
            except Exception:
                self.path_to_id_map[p.absolute()] = id

    def _load_baselines(self):
        if self.baseline_file.exists():
            try:
                with open(self.baseline_file, 'r') as f:
                    return json.load(f)
            except Exception as e:
                logger.error(f"Error loading baselines: {e}")
        return {}

    def _save_baselines(self):
        try:
            with open(self.baseline_file, 'w') as f:
                json.dump(self.baselines, f, indent=2)
        except Exception as e:
            logger.error(f"Error saving baselines: {e}")

    def _establish_initial_baselines(self):
        updated = False
        for observable_id, path in self.id_to_path.items():
            if observable_id not in self.baselines:
                val = self._calculate_metric(observable_id, path)
                if val is not None:
                    self.baselines[observable_id] = val
                    updated = True
        if updated:
            self._save_baselines()

    def get_baseline(self, observable_id):
        return self.baselines.get(observable_id)

    def _calculate_metric(self, observable_id, path):
        if not path.exists():
            if observable_id in ["malware_exe_id", "config_file_id"]:
                return "ABSENT"
            return 0
        
        if observable_id == "malware_exe_id" or observable_id == "config_file_id":
            # SHA256 integrity hash
            hasher = hashlib.sha256()
            try:
                with open(path, 'rb') as f:
                    while chunk := f.read(8192):
                        hasher.update(chunk)
                return hasher.hexdigest()
            except Exception as e:
                logger.error(f"Error hashing {path}: {e}")
                return "ABSENT"
                
        elif observable_id == "service_logs_dir_id":
            # File count inside the directory
            try:
                if path.is_dir():
                    return len([f for f in path.iterdir() if f.is_file()])
            except Exception as e:
                logger.error(f"Error counting files in {path}: {e}")
                return 0
                
        elif observable_id == "service_log_id":
            # Rolling error count using byte offset tracking
            try:
                if path.is_file():
                    size = path.stat().st_size
                    last_offset = self.log_offsets.get(path, 0)
                    
                    # If file was rotated or truncated, reset offset to 0
                    if size < last_offset:
                        last_offset = 0
                        
                    new_errors = 0
                    if size > last_offset:
                        with open(path, 'r', errors='ignore') as f:
                            f.seek(last_offset)
                            content = f.read()
                        lines = content.splitlines()
                        new_errors = sum(1 for line in lines if any(w in line.upper() for w in ["ERROR", "WARN", "FAIL", "CRITICAL"]))
                        
                    self.log_offsets[path] = size
                    return new_errors
            except Exception as e:
                logger.error(f"Error parsing log file {path}: {e}")
                return 0
                
        elif observable_id == "localtunnel_status_id":
            # localhost.run free anonymous tunnels serve plain HTTP on *.lhr.life
            # (port 443 returns WRONG_VERSION_NUMBER because it's not TLS).
            # Try the URL as-written first, then fall back to http://, then https://.
            #
            # NOTE: trycloudflare "quick tunnel" URLs are inherently ephemeral -
            # they rotate every time the tunnel process restarts, with no
            # guarantee the new URL is reachable, or even DNS-resolvable, right
            # away. That makes this check chronically noisy by design.
            #
            # Two independent breaker channels are used here:
            #  - "<id>" (shared with AnomalyDetectorModule): trips when the
            #    check is genuinely unhealthy (returns 0) often enough.
            #  - "<id>.probe" (owned by this method): trips when the probe
            #    itself keeps needing to fall back / log warnings before
            #    finding a response, even if it ultimately reports healthy
            #    (e.g. HEAD 501 followed by a GET 200 from the same dead
            #    tunnel's Cloudflare edge page). This is the "flaky but
            #    technically healthy" case that would otherwise log a
            #    warning every single cycle forever without ever tripping
            #    the anomaly-level breaker.
            # Keeping them separate avoids the two writers fighting over the
            # same counter (one resetting what the other just incremented).
            probe_check_name = f"{observable_id}.probe"
            stale = self.breaker.is_stale(observable_id)
            probe_stale = self.breaker.is_stale(probe_check_name)
            suppress_logs = stale or probe_stale
            try:
                url = None
                with open(path, 'r') as f:
                    for line in f:
                        line_strip = line.strip()
                        if line_strip.startswith("http://") or line_strip.startswith("https://"):
                            url = line_strip
                            break
                if not url:
                    if not suppress_logs:
                        logger.warning(f"No valid URL found in {path}")
                    self.breaker.record_failure(probe_check_name)
                    return 0

                import requests
                import urllib3
                urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
                headers = {"bypass-tunnel-reminder": "true"}

                candidates = [url]
                if url.startswith("https://"):
                    candidates.append("http://" + url[len("https://"):])
                elif url.startswith("http://"):
                    candidates.append("https://" + url[len("http://"):])

                # Any non-5xx response proves the tunnel + upstream are alive.
                # 204/401/403 from the auth-gated chat endpoint all count as healthy.
                probe_had_trouble = False
                for candidate in candidates:
                    for method in (requests.head, requests.get):
                        try:
                            resp = method(candidate, headers=headers, timeout=5, verify=False, allow_redirects=True)
                            if resp.status_code < 500:
                                if probe_had_trouble:
                                    self.breaker.record_failure(probe_check_name)
                                else:
                                    self.breaker.record_success(probe_check_name)
                                return 1
                            probe_had_trouble = True
                            if not suppress_logs:
                                logger.warning(f"Localtunnel {method.__name__.upper()} returned {resp.status_code} for {candidate}")
                        except requests.exceptions.SSLError:
                            # Expected on https:// against localhost.run free tunnels; move on.
                            pass
                        except Exception as e:
                            probe_had_trouble = True
                            if not suppress_logs:
                                logger.warning(f"Localtunnel {method.__name__.upper()} check failed for {candidate}: {e}")

                if not suppress_logs:
                    logger.error(f"Error checking localtunnel status for {path}: no candidate responded with <500.")
                self.breaker.record_failure(probe_check_name)
                return 0
            except Exception as e:
                if not suppress_logs:
                    logger.error(f"Error checking localtunnel status for {path}: {e}")
                self.breaker.record_failure(probe_check_name)
                return 0
                
        return None

    def process_event(self, path_str):
        self._update_reverse_map()
        current_path_resolved = Path(path_str).resolve()
        observable_id = self.path_to_id_map.get(current_path_resolved)

        if not observable_id:
            # Check if the event path is within a monitored directory observable
            for mon_id, mon_path_obj in self.id_to_path.items():
                if mon_path_obj.is_dir() and current_path_resolved.is_relative_to(mon_path_obj.resolve()):
                    observable_id = mon_id
                    break

        if not observable_id:
            return

        path = self.id_to_path[observable_id]
        current_val = self._calculate_metric(observable_id, path)
        if current_val is None:
            return

        if observable_id not in self.baselines:
            self.baselines[observable_id] = current_val
            self._save_baselines()

        baseline_val = self.baselines[observable_id]
        
        metrics = {
            "observable_id": observable_id,
            "path": str(path),
            "current_value": current_val,
            "baseline_value": baseline_val,
            "event_path": path_str
        }
        self.dispatch_metrics_callback(metrics)
