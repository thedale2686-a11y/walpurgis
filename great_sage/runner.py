import subprocess
import concurrent.futures
from .governor import get_optimal_workers

def execute_strategy(script_path, timeout=30):
    """Executes a single strategy vector within an isolated sandboxed process."""
    try:
        result = subprocess.run(
            ['python3', script_path],
            capture_output=True,
            text=True,
            timeout=timeout
        )
        return {
            "script": script_path,
            "returncode": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr
        }
    except subprocess.TimeoutExpired:
        return {
            "script": script_path,
            "returncode": -1,
            "stdout": "",
            "stderr": "Process terminated: Execution Timeout Breach"
        }

def run_swarm(strategy_paths):
    """Dispatches strategy scripts in parallel managed by the Great Sage governor."""
    workers = get_optimal_workers()
    outputs = []
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(execute_strategy, path): path for path in strategy_paths}
        for future in concurrent.futures.as_completed(futures):
            outputs.append(future.result())
            
    return outputs
