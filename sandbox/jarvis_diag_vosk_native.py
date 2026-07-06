"""
Test Vosk native utterance detection (AcceptWaveform returns True on utterance end).
No manual VAD silence counting. Vosk handles its own segmentation.
Say wake words during this 20s window.
"""
import sys, os, subprocess, json, math, array, time
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from vosk import Model, KaldiRecognizer

model = Model("/home/dale/model")
rec   = KaldiRecognizer(model, 16000)

proc = subprocess.Popen([
    "ffmpeg", "-fflags", "nobuffer", "-rtsp_transport", "tcp",
    "-i", "rtsp://localhost:8554/reolink_cam",
    "-vn", "-acodec", "pcm_s16le", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"
], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

WAKE_PHRASES = ["hey robot", "yo robot", "robot", "bot", "hey jarvis", "jarvis"]
results = []
t0 = time.time()
print(f"[test] Feeding camera audio directly to Vosk for 20s — say the wake word")

while time.time() - t0 < 20:
    data = proc.stdout.read(960)
    if not data or len(data) < 960: break

    if rec.AcceptWaveform(data):
        text = json.loads(rec.Result()).get("text", "").strip()
        if text:
            elapsed = time.time() - t0
            results.append(text)
            matched = any(p in text for p in WAKE_PHRASES)
            print(f"  [{elapsed:.1f}s] heard: {text!r}  {'✓ WAKE MATCH' if matched else ''}")
    else:
        partial = json.loads(rec.PartialResult()).get("partial","")
        if partial:
            pass  # suppress partial noise

proc.kill(); proc.wait()

print(f"\n[test] {len(results)} utterance(s) transcribed")
if results:
    print(f"[test] Vosk native detection WORKS on camera audio")
    sys.exit(0)
else:
    print(f"[test] Still no transcriptions — deeper issue with audio stream")
    sys.exit(1)
