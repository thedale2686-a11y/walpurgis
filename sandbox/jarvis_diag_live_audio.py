"""
Live audio diagnostic — runs the exact same pipeline as jarvis.py for 15s
and logs every frame's RMS, VAD state, onset events, and Vosk results.
Say the wake word while this runs.
"""
import sys, os, time, json, math, array, collections
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import subprocess, webrtcvad
from vosk import Model, KaldiRecognizer

STREAM_URL      = "rtsp://localhost:8554/reolink_cam"
VOSK_MODEL_PATH = "/home/dale/model"
AUDIO_CHUNK     = 960
WAKE_RMS_MIN    = 30
VAD_MODE        = 1
RUN_SECS        = 15

vad   = webrtcvad.Vad(VAD_MODE)
model = Model(VOSK_MODEL_PATH)
rec   = KaldiRecognizer(model, 16000)

proc = subprocess.Popen([
    "ffmpeg", "-fflags", "nobuffer", "-rtsp_transport", "tcp",
    "-i", STREAM_URL,
    "-vn", "-acodec", "pcm_s16le", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"
], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

vad_history = collections.deque(maxlen=30)
pre_buf     = collections.deque(maxlen=50)
speaking    = False
results     = []
t0          = time.time()
frame_count = 0

print(f"[diag] Recording {RUN_SECS}s — SAY THE WAKE WORD NOW")
print(f"[diag] onset threshold: RMS>{WAKE_RMS_MIN}, VAD 5/8 frames")
print()

while time.time() - t0 < RUN_SECS:
    data = proc.stdout.read(AUDIO_CHUNK)
    if not data or len(data) < AUDIO_CHUNK:
        print("[diag] stream disconnected")
        break

    samples = array.array('h', data)
    rms = math.sqrt(sum(s*s for s in samples) / len(samples))
    try:
        is_sp = vad.is_speech(data, 16000)
    except:
        is_sp = False
    vad_history.append(is_sp)
    frame_count += 1

    if not speaking:
        recent = list(vad_history)[-8:]
        if len(recent) >= 8 and sum(recent) >= 5 and rms > WAKE_RMS_MIN:
            speaking = True
            t_onset  = time.time() - t0
            rec.Reset()
            for f in pre_buf:
                rec.AcceptWaveform(f)
            rec.AcceptWaveform(data)
            print(f"  [onset] t={t_onset:.1f}s  rms={rms:.0f}  vad={sum(recent)}/8")
        else:
            pre_buf.append(data)
            # Log high-RMS or high-VAD frames even without onset
            if rms > WAKE_RMS_MIN * 0.7 or sum(list(vad_history)[-8:]) >= 3:
                elapsed = time.time() - t0
                print(f"  [near ] t={elapsed:.1f}s  rms={rms:.0f}  vad={sum(list(vad_history)[-8:])}/8  (below threshold)")
    else:
        rec.AcceptWaveform(data)
        non_sp = sum(1 for f in vad_history if not f)
        if len(vad_history) >= 30 and non_sp >= 24:
            speaking = False
            heard    = json.loads(rec.FinalResult()).get("text", "").strip()
            elapsed  = time.time() - t0
            results.append(heard)
            vad_history.clear()
            pre_buf.clear()
            print(f"  [heard] t={elapsed:.1f}s  text={heard!r}")

proc.kill()
proc.wait()

print(f"\n[diag] {frame_count} frames  {len(results)} result(s)")
print(f"[diag] Transcriptions: {results}")

if not results:
    # Check if we even got any near-threshold frames
    print("\nDIAGNOSIS: No speech detected at all.")
    print(f"  Either mic RMS never exceeded {WAKE_RMS_MIN} or VAD never hit 5/8 frames")
    print(f"  Try lowering WAKE_RMS_MIN further or check camera mic is capturing audio")
    sys.exit(1)

sys.exit(0)
