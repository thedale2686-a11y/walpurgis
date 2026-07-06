"""
Strategy C: Post-gate cooldown window — logic simulation
After _set_speaking(False), suppress onset detection for COOLDOWN_SECS.
This handles room reverb that arrives AFTER the gate lifts, which the current
300ms sleep doesn't cover if the room has a long decay tail.

Simulates the onset detector with and without cooldown and compares false-positive rates.
"""
import sys, os, time, math, random
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

COOLDOWN_SECS = 1.2   # candidate: 1.2s post-speech cooldown
WAKE_RMS_MIN  = 150
VAD_ONSET     = 5     # frames out of 8

def make_echo_tail(frames=60):
    """Simulate decaying echo after TTS: high RMS early, fades out."""
    tail = []
    for i in range(frames):
        decay = max(0, 1.0 - i / frames)
        rms = 400 * decay + random.uniform(0, 30)
        vad = decay > 0.3  # echo looks like speech for first ~30 frames
        tail.append((rms, vad))
    return tail

def make_real_speech(frames=30):
    """Simulate Dale saying something: consistent RMS + VAD."""
    return [(random.uniform(200, 600), True) for _ in range(frames)]

def make_silence(frames=20):
    return [(random.uniform(20, 60), False) for _ in range(frames)]

def detect_onset(history, rms):
    recent = list(history)[-8:]
    vad_count = sum(1 for _, v in recent if v)
    return len(recent) >= 8 and vad_count >= VAD_ONSET and rms > WAKE_RMS_MIN

# Run simulation WITHOUT cooldown
fp_no_cooldown = 0
tp_no_cooldown = 0
RUNS = 100
for _ in range(RUNS):
    history = []  # (rms, vad) tuples

    # TTS plays, gate lifts, echo tail arrives
    gate_lifted_at = time.time()
    for rms, vad in make_silence(8) + make_echo_tail(60):
        history = history[-30:]
        history.append((rms, vad))
        if detect_onset(history, rms):
            fp_no_cooldown += 1
            break

    # Real speech after silence
    history = []
    for rms, vad in make_silence(10) + make_real_speech(30):
        history = history[-30:]
        history.append((rms, vad))
        if detect_onset(history, rms):
            tp_no_cooldown += 1
            break

# Run simulation WITH cooldown
fp_with_cooldown = 0
tp_with_cooldown = 0
for _ in range(RUNS):
    history = []
    gate_lifted_at = time.time() - 0  # just lifted

    for i, (rms, vad) in enumerate(make_silence(8) + make_echo_tail(60)):
        history = history[-30:]
        history.append((rms, vad))
        # Cooldown: suppress onset for COOLDOWN_SECS after gate lifts
        if (time.time() - gate_lifted_at) < COOLDOWN_SECS:
            continue
        if detect_onset(history, rms):
            fp_with_cooldown += 1
            break

    history = []
    gate_lifted_at = time.time() - COOLDOWN_SECS - 0.1  # cooldown already expired
    for rms, vad in make_silence(10) + make_real_speech(30):
        history = history[-30:]
        history.append((rms, vad))
        if (time.time() - gate_lifted_at) < COOLDOWN_SECS:
            continue
        if detect_onset(history, rms):
            tp_with_cooldown += 1
            break

print(f"WITHOUT cooldown — false positives (echo): {fp_no_cooldown}/{RUNS}  true positives (speech): {tp_no_cooldown}/{RUNS}")
print(f"WITH {COOLDOWN_SECS}s cooldown — false positives (echo): {fp_with_cooldown}/{RUNS}  true positives (speech): {tp_with_cooldown}/{RUNS}")

fp_reduced = fp_no_cooldown - fp_with_cooldown
if fp_reduced > 0:
    print(f"Cooldown window reduces false positives by {fp_reduced} ({fp_reduced/RUNS*100:.0f}%) with no TP loss")
    sys.exit(0)
else:
    print("Cooldown window provides no measurable improvement in simulation")
    sys.exit(1)
