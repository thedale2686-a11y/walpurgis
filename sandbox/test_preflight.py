import os
import sys
import time
import json

# Ensure parent directory is in Python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from great_sage.runner import run_swarm
from predator.analyzer import load_registry, save_registry

def clean_registry():
    # Set registry to a clean dictionary structure
    empty_registry = {"dead_ends": {}, "resource_faults": {}}
    save_registry(empty_registry)
    print("[*] Registry cleaned for testing.")

if __name__ == "__main__":
    print("[*] Starting Pre-Flight and PREDATOR Integration Verification Loop...")
    clean_registry()
    
    # 1. Create a script that tries to import a non-existent module
    bad_script_path = "sandbox/strategy_bad.py"
    with open(bad_script_path, "w") as f:
        f.write("import fake_module_for_testing\nprint('Should not run!')\n")
    print(f"[*] Created testing script: {bad_script_path}")
    
    # 2. First Run - Should execute, fail, and get registered by PREDATOR
    print("[*] Run 1: Dispatching bad script...")
    results = run_swarm([bad_script_path])
    
    res1 = results[0]
    print(f"    - Return code: {res1['returncode']}")
    print(f"    - Stderr: {res1['stderr'].strip()}")
    
    # Check registry content
    registry = load_registry()
    print(f"[*] Current registry state: {json.dumps(registry, indent=2)}")
    
    # Ensure NO_MODULE_FAKE_MODULE_FOR_TESTING is in registry with confidence 1.0
    key = "NO_MODULE_FAKE_MODULE_FOR_TESTING"
    if key in registry["dead_ends"] and registry["dead_ends"][key]["confidence"] == 1.0:
        print("[✓] PREDATOR successfully captured and registered the missing module constraint with 1.0 confidence.")
    else:
        print("[X] PREDATOR did not register the constraint correctly!")
        
    # 3. Second Run - The Pre-Flight Static Analyzer should intercept it and raise PRE_FLIGHT_BREACH
    print("\n[*] Run 2: Dispatching bad script again (Pre-Flight interception)...")
    results = run_swarm([bad_script_path])
    
    res2 = results[0]
    print(f"    - Return code: {res2['returncode']}")
    print(f"    - Stderr: {res2['stderr'].strip()}")
    
    if res2['returncode'] == -2 and "PRE_FLIGHT_BREACH" in res2['stderr']:
        print("[✓] Pre-Flight Static Analyzer successfully intercepted the execution.")
    else:
        print("[X] Pre-Flight Analyzer failed to block the execution!")
        
    # 4. Clean up files
    if os.path.exists(bad_script_path):
        os.remove(bad_script_path)
    clean_registry()
    print("[*] Verification cycle complete.")
