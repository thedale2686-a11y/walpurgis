import time
import sys
import os

# Ensure the parent directory is in PYTHONPATH so great_sage can be imported
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from great_sage.runner import run_swarm

if __name__ == "__main__":
    print("[*] Generating active processing swarm vectors...")
    
    # Create 4 temporary micro-strategies to test core scaling
    strategy_files = []
    for i in range(4):
        path = f"sandbox/strategy_{i}.py"
        with open(path, "w") as f:
            f.write(f"import time\nprint('Vector {i} active')\ntime.sleep(1)\n")
        strategy_files.append(path)
        
    print("[*] Dispatching parallel swarm under Great Sage CPU cap...")
    start = time.time()
    results = run_swarm(strategy_files)
    end = time.time()
    
    for res in results:
        if res['returncode'] == 0:
            print(f"[✓] {res['script']} executed successfully.")
        else:
            print(f"[X] {res['script']} failed: {res['stderr']}")
            
    print(f"[*] Swarm verification cycle complete in {end - start:.2f} seconds.")
