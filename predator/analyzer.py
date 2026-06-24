import json
import re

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
        
    return "GENERIC_EXECUTION_FAILURE"

def update_registry(stderr_string, registry_path="predator/registry.json"):
    """Appends structural blocks cleanly into the persistent ledger memory."""
    constraint = extract_constraint(stderr_string)
    if not constraint:
        return
        
    try:
        with open(registry_path, "r") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        data = {"dead_ends": [], "resource_faults": []}
        
    if constraint not in data["dead_ends"]:
        data["dead_ends"].append(constraint)
        
        with open(registry_path, "w") as f:
            json.dump(data, f, indent=4)
