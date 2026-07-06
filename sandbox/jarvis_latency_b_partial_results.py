"""
Strategy B: Vosk partial result end-of-speech detection
Current approach: wait for 20/30 frames of silence (600ms minimum dead time).
Alternative: monitor PartialResult() — when it stops changing for 400ms, the
speaker has paused. Submit immediately without waiting for the full silence window.
This can shave 200-400ms off every turn.
Simulate both approaches and compare.
"""
import sys, os, time, json, collections
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

VOSK_MODEL_PATH = "/home/dale/model"
AUDIO_CHUNK = 960

try:
    from vosk import Model, KaldiRecognizer
except ImportError as e:
    print(f"FAIL: {e}"); sys.exit(1)

model = Model(VOSK_MODEL_PATH)

# Simulate a speech segment: 2s of "speech" frames then 0.8s silence
# Use a real WAV if available, otherwise synthetic silence
import array, struct, math, random

def make_audio_chunk(is_speech=True, rms=300):
    """Generate a synthetic PCM chunk."""
    samples = []
    for _ in range(960):
        if is_speech:
            v = int(rms * math.sin(random.uniform(0, 6.28)) + random.uniform(-50, 50))
        else:
            v = int(random.uniform(-20, 20))
        samples.append(max(-32767, min(32767, v)))
    return array.array('h', samples).tobytes()

# Build a fake utterance: 60 speech frames + 30 silence frames
speech_frames  = [make_audio_chunk(True,  400) for _ in range(60)]
silence_frames = [make_audio_chunk(False, 10)  for _ in range(30)]
utterance = speech_frames + silence_frames

# ── Approach 1: silence-frame counting (current) ──────────────────────────────
rec1 = KaldiRecognizer(model, 16000)
import webrtcvad
vad = webrtcvad.Vad(1)
vad_history = collections.deque(maxlen=30)
speaking = False
t_start = None
t_submitted_1 = None

for frame in utterance:
    try: is_sp = vad.is_speech(frame, 16000)
    except: is_sp = False
    vad_history.append(is_sp)

    if not speaking:
        recent = list(vad_history)[-8:]
        if len(recent) >= 8 and sum(recent) >= 5:
            speaking = True
            t_start = time.perf_counter()
            rec1.Reset()
    else:
        rec1.AcceptWaveform(frame)
        non_sp = sum(1 for f in vad_history if not f)
        if len(vad_history) >= 30 and non_sp >= 20:
            t_submitted_1 = time.perf_counter()
            break

latency_1 = (t_submitted_1 - t_start) * 1000 if t_submitted_1 else None

# ── Approach 2: partial result staleness detection ────────────────────────────
rec2 = KaldiRecognizer(model, 16000)
speaking = False
t_start = None
t_submitted_2 = None
last_partial = ""
last_partial_change = None
STALE_MS = 400  # submit if partial hasn't changed in 400ms

for frame in utterance:
    try: is_sp = vad.is_speech(frame, 16000)
    except: is_sp = False
    vad_history.append(is_sp)

    if not speaking:
        recent = list(vad_history)[-8:]
        if len(recent) >= 8 and sum(recent) >= 5:
            speaking = True
            t_start = time.perf_counter()
            last_partial_change = time.perf_counter()
            rec2.Reset()
    else:
        rec2.AcceptWaveform(frame)
        partial = json.loads(rec2.PartialResult()).get("partial", "")
        if partial != last_partial:
            last_partial = partial
            last_partial_change = time.perf_counter()
        elif last_partial and (time.perf_counter() - last_partial_change) * 1000 > STALE_MS:
            t_submitted_2 = time.perf_counter()
            break

latency_2 = (t_submitted_2 - t_start) * 1000 if t_submitted_2 else None

print(f"Approach 1 (silence-frame 20/30): {latency_1:.0f}ms" if latency_1 else "Approach 1: never fired")
print(f"Approach 2 (partial stale {STALE_MS}ms): {latency_2:.0f}ms" if latency_2 else "Approach 2: never fired")

if latency_1 and latency_2:
    saved = latency_1 - latency_2
    print(f"Savings: {saved:.0f}ms per turn ({saved/latency_1*100:.0f}% faster)")
    if saved > 100:
        print("RECOMMENDATION: switch to partial-result staleness detection")
        sys.exit(0)
    else:
        print("Savings marginal — current approach acceptable")
        sys.exit(1)
else:
    print("FAIL: one approach never triggered")
    sys.exit(1)
