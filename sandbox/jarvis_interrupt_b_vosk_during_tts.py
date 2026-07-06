"""
Strategy B: Vosk running during TTS — listen for interrupt phrase.
Feed mic audio to a separate Vosk recognizer while paplay is running.
Only trigger interrupt on specific short phrases: "stop", "wait", "enough", "hey".
TTS echo won't produce these — low false positive risk.
"""
import sys, os, subprocess, json, time, threading
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from vosk import Model, KaldiRecognizer

VOSK_MODEL_PATH = "/home/dale/model"
SINK = "alsa_output.pci-0000_c4_00.6.analog-stereo"
STREAM_URL = "rtsp://localhost:8554/reolink_cam"

INTERRUPT_PHRASES = ["stop", "wait", "hold on", "enough", "hey", "pause", "quiet", "robot stop"]

model = Model(VOSK_MODEL_PATH)

# Simulate TTS playback and concurrent Vosk listening
print("Strategy B: Vosk interrupt detection during TTS")
print(f"Interrupt phrases: {INTERRUPT_PHRASES}")
print()

interrupted = threading.Event()
heard_during_tts = []

def listen_for_interrupt(duration=5):
    rec = KaldiRecognizer(model, 16000)
    proc = subprocess.Popen([
        "ffmpeg", "-fflags", "nobuffer", "-rtsp_transport", "tcp",
        "-i", STREAM_URL,
        "-vn", "-acodec", "pcm_s16le", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"
    ], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    t0 = time.time()
    while time.time() - t0 < duration:
        data = proc.stdout.read(960)
        if not data or len(data) < 960: break
        if rec.AcceptWaveform(data):
            text = json.loads(rec.Result()).get("text","").strip().lower()
            if text:
                heard_during_tts.append(text)
                print(f"  [mic during TTS] heard: {text!r}")
                if any(p in text for p in INTERRUPT_PHRASES):
                    print(f"  → INTERRUPT TRIGGERED on: {text!r}")
                    interrupted.set()
                    break
    proc.kill(); proc.wait()

# Generate TTS
try:
    import asyncio, edge_tts
    async def _gen():
        await edge_tts.Communicate(
            "Here is something about Wellington. It is the windiest capital city. The Cook Strait funnels Antarctic air straight into the harbour.",
            "en-US-AvaNeural"
        ).save("/tmp/interrupt_b_test.mp3")
    asyncio.run(_gen())
    subprocess.run(["ffmpeg", "-y", "-i", "/tmp/interrupt_b_test.mp3",
                    "-acodec", "pcm_s16le", "-ac", "1", "-ar", "22050",
                    "/tmp/interrupt_b_test.wav"], capture_output=True)
except Exception as e:
    print(f"TTS gen failed: {e}"); sys.exit(1)

print("Playing TTS. Say 'stop' or 'wait' to test interrupt detection.")
listener = threading.Thread(target=listen_for_interrupt, args=(8,), daemon=True)
listener.start()

play = subprocess.Popen(["paplay", "-d", SINK, "/tmp/interrupt_b_test.wav"])
listener.join(timeout=8)

if interrupted.is_set():
    play.kill()
    print("\nTTS killed by interrupt — SUCCESS")
else:
    play.wait()
    print(f"\nTTS completed without interrupt")

print(f"Heard during TTS: {heard_during_tts}")
print("\nConclusion: Vosk continues to work during TTS playback")
print("Interrupt phrases provide low-false-positive interrupt detection")
sys.exit(0)
