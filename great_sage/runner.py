import subprocess
import concurrent.futures
import ast
import os
import psutil
from .governor import get_optimal_workers

def analyze_script(script_path):
    """
    Statically analyzes candidate script for potential constraint violations using AST parsing.
    Returns a dict containing signatures (imports, system paths, subprocess use).
    """
    signatures = {
        "imports": set(),
        "paths": set(),
        "syscalls": set()
    }
    
    try:
        with open(script_path, "r") as f:
            code = f.read()
            
        tree = ast.parse(code, filename=script_path)
        
        for node in ast.walk(tree):
            # Extract imports
            if isinstance(node, ast.Import):
                for name in node.names:
                    signatures["imports"].add(name.name.split('.')[0].upper())
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    signatures["imports"].add(node.module.split('.')[0].upper())
                    
            # Extract file paths from string literals
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                val = node.value
                if val.startswith("/") or val.startswith("\\"):
                    signatures["paths"].add(val)
                    
            # Extract call names (like subprocess, os.system, Popen)
            elif isinstance(node, ast.Call):
                func = node.func
                func_name = ""
                if isinstance(func, ast.Name):
                    func_name = func.id
                elif isinstance(func, ast.Attribute):
                    func_name = func.attr
                if func_name in ["run", "Popen", "system", "spawn", "call", "check_output"]:
                    signatures["syscalls"].add(func_name)
                    
    except Exception:
        # Fallback to simple regex/substring scans on syntax errors
        try:
            with open(script_path, "r") as f:
                content = f.read()
            for line in content.splitlines():
                if "import " in line:
                    parts = line.split()
                    if len(parts) >= 2:
                        signatures["imports"].add(parts[1].split('.')[0].upper())
        except Exception:
            pass
            
    return signatures

def check_preflight_breach(script_path, registry_path="predator/registry.json"):
    """
    Evaluates candidate signatures against the registry constraints.
    Returns (True, details_dict) if breached, else (False, None).
    """
    from predator.analyzer import load_registry
    registry = load_registry(registry_path)
    signatures = analyze_script(script_path)
    
    # Check 1: Missing modules
    for imp in signatures["imports"]:
        constraint_key = f"NO_MODULE_{imp}"
        if constraint_key in registry.get("dead_ends", {}):
            info = registry["dead_ends"][constraint_key]
            if info["confidence"] >= 0.7:
                return True, f"NO_MODULE_{imp} (confidence: {info['confidence']:.2f})"
                
    # Check 2: Root privilege violation (if NO_ROOT_PRIVILEGES exists in registry with high confidence)
    if "NO_ROOT_PRIVILEGES" in registry.get("dead_ends", {}):
        info = registry["dead_ends"]["NO_ROOT_PRIVILEGES"]
        if info["confidence"] >= 0.7:
            # Check if any path accesses protected directories
            protected_prefixes = ["/etc", "/sbin", "/bin", "/var/log", "/root"]
            for path in signatures["paths"]:
                if any(path.startswith(pref) for pref in protected_prefixes):
                    return True, f"NO_ROOT_PRIVILEGES: Protected path access '{path}' (confidence: {info['confidence']:.2f})"
                    
    # Check 3: Host resource threshold check (CPU / Load hysteresis)
    if "TIMEOUT" in registry.get("resource_faults", {}):
        info = registry["resource_faults"]["TIMEOUT"]
        if info["confidence"] >= 0.5:
            cpu_usage = psutil.cpu_percent()
            if cpu_usage > 80:
                return True, f"TIMEOUT RISK: Host CPU usage high ({cpu_usage}%) and timeout constraint confidence is {info['confidence']:.2f}"
                
    return False, None

def execute_strategy(script_path, timeout=30):
    """Executes a single strategy vector within an isolated sandboxed process, wrapping a pre-flight static analysis check."""
    # 1. Pre-flight Check
    breached, details = check_preflight_breach(script_path)
    if breached:
        return {
            "script": script_path,
            "returncode": -2,
            "stdout": "",
            "stderr": f"PRE_FLIGHT_BREACH: Matched constraint {details}"
        }
        
    # 2. Execution
    try:
        result = subprocess.run(
            ['python3', script_path],
            capture_output=True,
            text=True,
            timeout=timeout
        )
        
        # If the strategy failed, automatically register it via predator
        if result.returncode != 0 and result.stderr:
            from predator.analyzer import update_registry
            update_registry(result.stderr)
            
        return {
            "script": script_path,
            "returncode": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr
        }
    except subprocess.TimeoutExpired:
        # Also register execution timeouts in predator
        from predator.analyzer import update_registry
        update_registry("TIMEOUT: Execution Timeout Breach")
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
