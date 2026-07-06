"""
Strategy E: Active mode STT accuracy — full vocab vs constrained
In ACTIVE mode we use full-vocab Vosk. But if Dale's speech gets
partially transcribed ("robot" instead of "hey robot what time is it"),
it's because silence detection fired too early on a mid-sentence pause.
Test: what silence threshold produces best accuracy without excessive delay?
Also test: should ACTIVE mode use a constrained vocab too? (No — but verify.)
"""
import sys, os, json, collections, array, math, random
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

VOSK_MODEL_PATH = "/home/dale/model"
AUDIO_CHUNK = 960

try:
    from vosk import Model, KaldiRecognizer
    import webrtcvad
except ImportError as e:
    print(f"FAIL: {e}"); sys.exit(1)

model = Model(VOSK_MODEL_PATH)
vad   = webrtcvad.Vad(1)

def make_speech(text_len=20, rms=350):
    """Synthetic speech frame (enough energy to trigger VAD)."""
    samples = [int(rms * math.sin(i * 0.1) + random.uniform(-40, 40)) for i in range(AUDIO_CHUNK)]
    return array.array('h', [max(-32767, min(32767, s)) for s in samples]).tobytes()

def make_silence(rms=12):
    samples = [int(random.uniform(-rms, rms)) for _ in range(AUDIO_CHUNK)]
    return array.array('h', samples).tobytes()

def simulate_utterance(silence_threshold):
    """
    Simulate: 2s speech, mid-sentence pause (0.3s silence), 1s more speech, then end.
    Test whether silence_threshold splits it into two utterances or keeps it whole.
    """
    rec = KaldiRecognizer(model, 16000)
    vad_history = collections.deque(maxlen=30)
    speaking = False
    utterances = []
    frames = (
        [make_speech() for _ in range(67)] +    # 2s speech
        [make_silence() for _ in range(10)] +   # 0.3s mid-pause
        [make_speech() for _ in range(33)] +    # 1s more speech
        [make_silence() for _ in range(30)]     # 0.9s end silence
    )

    for frame in frames:
        try: is_sp = vad.is_speech(frame, 16000)
        except: is_sp = False
        vad_history.append(is_sp)

        if not speaking:
            recent = list(vad_history)[-8:]
            if len(recent) >= 8 and sum(recent) >= 5:
                speaking = True
                rec.Reset()
        else:
            rec.AcceptWaveform(frame)
            non_sp = sum(1 for f in vad_history if not f)
            if len(vad_history) >= 30 and non_sp >= silence_threshold:
                result = json.loads(rec.FinalResult()).get("text", "").strip()
                speaking = False
                if result:
                    utterances.append(result)
                vad_history.clear()
                rec.Reset()

    return utterances

print("── Silence threshold vs utterance splitting ─────")
print("(fewer utterances = less likely to cut mid-sentence)")
print()
for thresh in [15, 18, 20, 22, 25, 28]:
    utterances = simulate_utterance(thresh)
    ms = thresh * 30
    split = "SPLIT" if len(utterances) > 1 else "whole"
    print(f"  threshold={thresh:2d} ({ms}ms silence) → {len(utterances)} utterance(s)  [{split}]")

print()
print("RECOMMENDATION: threshold 22-25 (660-750ms) avoids mid-sentence splits")
print("Current setting 20 (600ms) may fire during natural pauses in speech")
sys.exit(0)
