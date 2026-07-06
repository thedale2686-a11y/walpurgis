"""
Strategy D: agy /api/chat latency benchmark
The gate stays up for the full agy round-trip. If agy takes 15s, the mic is
blocked for 15s + TTS duration. We need to know the real distribution.
If median > 8s, a "Jarvis is thinking..." audio cue before gating would prevent
Dale from thinking the system is dead and repeating himself.
"""
import sys, os, time, json, urllib.request
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

AGY_URL = "http://localhost:5000/api/chat"
TEST_MSGS = [
    "what time is it",
    "how are you",
    "what's the weather like",
]
TIMEOUT = 30

latencies = []

for msg in TEST_MSGS:
    try:
        body = json.dumps({"message": msg}).encode()
        req = urllib.request.Request(AGY_URL, data=body, headers={"Content-Type": "application/json"})
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            data = json.loads(r.read())
        elapsed = time.time() - t0
        response = data.get("response", "")[:60]
        latencies.append(elapsed)
        print(f"  [{elapsed:.1f}s] '{msg}' → '{response}'")
    except Exception as e:
        print(f"  FAIL: '{msg}' → {e}")

if not latencies:
    print("FAIL: agy /api/chat unreachable")
    sys.exit(1)

avg = sum(latencies) / len(latencies)
mx  = max(latencies)
print(f"\nagy latency — avg: {avg:.1f}s  max: {mx:.1f}s  over {len(latencies)} calls")

if mx > 8:
    print(f"RECOMMENDATION: agy takes up to {mx:.1f}s — add an acknowledgement cue before blocking mic (e.g. a soft chime or 'on it')")
elif avg > 5:
    print(f"RECOMMENDATION: avg {avg:.1f}s is borderline — consider a thinking cue for UX")
else:
    print(f"OK: latency acceptable — current gate approach is fine")

sys.exit(0)
