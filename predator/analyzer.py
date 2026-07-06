import json
import re
import time

def extract_constraint(stderr_string):
    """Parses raw tracebacks to extract clear environmental block definitions."""
    if not stderr_string:
        return None
        
    # Track common environment blocks
    if "ModuleNotFoundError" in stderr_string:
        match = re.search(r"ModuleNotFoundError: No module named '(\w+)'", stderr_string)
        if match:
            return f"NO_MODULE_{match.group(1).upper()}"
            
    if "PermissionError" in stderr_string:
        return "NO_ROOT_PRIVILEGES"
        
    if "TIMEOUT" in stderr_string or "TimeoutExpired" in stderr_string:
        return "TIMEOUT"
        
    return "GENERIC_EXECUTION_FAILURE"

def load_registry(registry_path="predator/registry.json", decay_factor=0.5, time_window=60):
    """Loads the registry and applies time-based exponential decay to transient constraints."""
    try:
        with open(registry_path, "r") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        data = {"dead_ends": {}, "resource_faults": {}}

    # Handle schema upgrade from lists to dicts
    if not isinstance(data.get("dead_ends"), dict):
        data["dead_ends"] = {}
    if not isinstance(data.get("resource_faults"), dict):
        data["resource_faults"] = {}

    current_time = time.time()
    modified = False

    # Apply decay to transient entries
    for category in ["dead_ends", "resource_faults"]:
        keys_to_purge = []
        for key, info in data[category].items():
            if info.get("transient", True):
                last_obs = info.get("last_observed", current_time)
                elapsed = current_time - last_obs
                if elapsed > time_window:
                    decays = int(elapsed // time_window)
                    info["confidence"] *= (decay_factor ** decays)
                    info["last_observed"] = current_time - (elapsed % time_window)
                    modified = True
                    
                    if info["confidence"] < 0.05:
                        keys_to_purge.append(key)
        for key in keys_to_purge:
            del data[category][key]
            modified = True

    if modified:
        save_registry(data, registry_path)
    return data

def save_registry(data, registry_path="predator/registry.json"):
    try:
        with open(registry_path, "w") as f:
            json.dump(data, f, indent=4)
    except Exception as e:
        print(f"Error saving registry: {e}")

def update_registry(stderr_string, registry_path="predator/registry.json"):
    """Appends structural blocks cleanly into the persistent ledger memory."""
    constraint = constraint_name = extract_constraint(stderr_string)
    if not constraint:
        return
        
    data = load_registry(registry_path)
    
    # Determine error parameters
    is_transient = True
    initial_confidence = 0.5
    
    if constraint.startswith("NO_MODULE_") or constraint == "NO_ROOT_PRIVILEGES":
        is_transient = False
        initial_confidence = 1.0
    elif constraint == "TIMEOUT":
        is_transient = True
        initial_confidence = 0.2
        
    category = "dead_ends"
    if constraint in ["TIMEOUT", "GENERIC_EXECUTION_FAILURE"]:
        category = "resource_faults"
        
    if constraint not in data[category]:
        data[category][constraint] = {
            "confidence": initial_confidence,
            "hits": 1,
            "transient": is_transient,
            "last_observed": time.time()
        }
    else:
        info = data[category][constraint]
        info["hits"] += 1
        info["last_observed"] = time.time()
        if info["transient"]:
            info["confidence"] = min(1.0, info["confidence"] + 0.3)
        else:
            info["confidence"] = 1.0
            
    save_registry(data, registry_path)
