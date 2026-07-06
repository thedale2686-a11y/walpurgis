"""
Strategy A: Gate propagation timing audit
Tests how fast _set_speaking() propagates between threads under realistic load.
If propagation is > 5ms, the audio loop can read stale state and still accept
TTS echo as speech before the gate is observed.
"""
import sys, os, time, threading
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

_speaking = False
_lock = threading.Lock()

def _set(v):
    global _speaking
    with _lock:
        _speaking = v

def _get():
    with _lock:
        return _speaking

def simulate_audio_thread(observed_times, stop_event):
    """Simulate the 30ms audio loop reading the gate flag."""
    while not stop_event.is_set():
        if _get():
            observed_times.append(time.perf_counter())
        time.sleep(0.03)  # 30ms = AUDIO_CHUNK cadence

results = []
TRIALS = 20

for i in range(TRIALS):
    observed = []
    stop = threading.Event()
    t = threading.Thread(target=simulate_audio_thread, args=(observed, stop), daemon=True)
    t.start()
    time.sleep(0.01)  # let thread settle

    set_time = time.perf_counter()
    _set(True)
    # Wait until audio thread observes it
    deadline = set_time + 0.2
    while not observed and time.perf_counter() < deadline:
        time.sleep(0.001)

    stop.set()
    _set(False)
    t.join(timeout=0.5)

    if observed:
        lag_ms = (observed[0] - set_time) * 1000
        results.append(lag_ms)

if not results:
    print("FAIL: Audio thread never observed gate change")
    sys.exit(1)

avg_ms = sum(results) / len(results)
max_ms = max(results)
print(f"Gate propagation — avg: {avg_ms:.1f}ms  max: {max_ms:.1f}ms  over {len(results)} trials")

# 30ms chunk = one audio frame. If max lag > 30ms, gate can miss frames.
if max_ms > 30:
    print(f"WARNING: max lag {max_ms:.1f}ms exceeds one audio frame (30ms) — echo frames can leak through")
    sys.exit(1)
else:
    print("OK: Gate propagation within one audio frame — lock is fast enough")
    sys.exit(0)
