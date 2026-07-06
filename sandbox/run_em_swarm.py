"""
run_em_swarm.py
Walpurgis swarm launcher for EM topology open problems.
"""
import time
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from great_sage.runner import run_swarm

if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    strategies = [
        os.path.join(here, "strat_battye_sutcliffe.py"),
        os.path.join(here, "strat_boson_spectrum.py"),
        os.path.join(here, "strat_np_splitting.py"),
        os.path.join(here, "strat_ideal_trefoil.py"),
        os.path.join(here, "strat_alpha_constraint.py"),
    ]

    print("[*] Walpurgis EM topology swarm — 5 strategies")
    start = time.time()
    results = run_swarm(strategies)
    elapsed = time.time() - start

    for res in results:
        name = os.path.basename(res['script'])
        if res['returncode'] == 0:
            print(f"\n{'='*60}")
            print(f"[✓] {name}")
            print(f"{'='*60}")
            print(res['stdout'])
        else:
            print(f"\n[✗] {name} FAILED:")
            print(res['stderr'][:500])

    print(f"\n[*] Swarm complete in {elapsed:.1f}s")
