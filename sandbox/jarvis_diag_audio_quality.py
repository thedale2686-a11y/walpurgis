"""
Diagnose why Vosk returns empty on camera audio.
Tests: byte order, sample values, frequency content, and tries transcribing
a known good audio source (system mic if available) for comparison.
"""
import sys, os, subprocess, math, array, json, struct
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from vosk import Model, KaldiRecognizer

VOSK_MODEL_PATH = "/home/dale/model"
STREAM_URL      = "rtsp://localhost:8554/reolink_cam"

model = Model(VOSK_MODEL_PATH)

# ── Test 1: capture 3s of camera audio and inspect raw bytes ─────────────────
print("=== Test 1: Raw audio inspection ===")
proc = subprocess.Popen([
    "ffmpeg", "-fflags", "nobuffer", "-rtsp_transport", "tcp",
    "-i", STREAM_URL,
    "-vn", "-acodec", "pcm_s16le", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"
], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

raw = b""
for _ in range(100):
    chunk = proc.stdout.read(960)
    if len(chunk) < 960: break
    raw += chunk
proc.kill(); proc.wait()

samples = array.array('h', raw)
rms = math.sqrt(sum(s*s for s in samples)/len(samples)) if samples else 0
peak = max(abs(s) for s in samples) if samples else 0
print(f"  Bytes: {len(raw)}  Samples: {len(samples)}  Duration: {len(samples)/16000:.1f}s")
print(f"  RMS: {rms:.1f}  Peak: {peak}")
print(f"  First 8 samples: {list(samples[:8])}")
print(f"  Non-zero samples: {sum(1 for s in samples if abs(s) > 10)}/{len(samples)}")

# ── Test 2: feed camera audio to Vosk and check partial results ───────────────
print("\n=== Test 2: Vosk partial results on camera audio ===")
proc = subprocess.Popen([
    "ffmpeg", "-fflags", "nobuffer", "-rtsp_transport", "tcp",
    "-i", STREAM_URL,
    "-vn", "-acodec", "pcm_s16le", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"
], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

rec = KaldiRecognizer(model, 16000)
partials_seen = set()
for _ in range(200):
    chunk = proc.stdout.read(960)
    if len(chunk) < 960: break
    rec.AcceptWaveform(chunk)
    p = json.loads(rec.PartialResult()).get("partial", "")
    if p and p not in partials_seen:
        partials_seen.add(p)
        print(f"  partial: {p!r}")

final = json.loads(rec.FinalResult()).get("text","")
print(f"  final: {final!r}")
proc.kill(); proc.wait()

if not partials_seen and not final:
    print("  Vosk produced nothing from 6s of camera audio")

# ── Test 3: check available local mic sources ────────────────────────────────
print("\n=== Test 3: Local audio input sources ===")
r = subprocess.run("pactl list sources short", shell=True, capture_output=True, text=True)
for line in r.stdout.strip().splitlines():
    print(f"  {line}")

# Check for any USB or PCI audio input (not monitor sources)
real_inputs = [l for l in r.stdout.splitlines() if "monitor" not in l.lower()]
if real_inputs:
    print(f"\n  Real input sources found: {len(real_inputs)}")
    for l in real_inputs:
        print(f"    {l}")
else:
    print("\n  No local mic inputs — camera RTSP is the only audio source")

# ── Test 4: try transcribing pre-recorded English speech ─────────────────────
print("\n=== Test 4: Vosk sanity check on synthetic speech ===")
import wave, io
try:
    # Use espeak to generate known speech and test Vosk transcribes it
    r = subprocess.run(
        ["espeak", "-v", "en", "--stdout", "robot"],
        capture_output=True
    )
    if r.returncode == 0 and r.stdout:
        # espeak outputs WAV, convert to raw PCM 16kHz
        conv = subprocess.run(
            ["ffmpeg", "-y", "-i", "pipe:0", "-acodec", "pcm_s16le",
             "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1"],
            input=r.stdout, capture_output=True
        )
        if conv.stdout:
            rec2 = KaldiRecognizer(model, 16000)
            for i in range(0, len(conv.stdout), 960):
                chunk = conv.stdout[i:i+960]
                if len(chunk) == 960:
                    rec2.AcceptWaveform(chunk)
            result = json.loads(rec2.FinalResult()).get("text","")
            print(f"  espeak 'robot' → Vosk heard: {result!r}")
            if "robot" in result:
                print("  Vosk model works fine — issue is camera audio quality")
            else:
                print("  Vosk didn't get 'robot' even from clean espeak audio")
except FileNotFoundError:
    print("  espeak not available — skipping")

sys.exit(0)
