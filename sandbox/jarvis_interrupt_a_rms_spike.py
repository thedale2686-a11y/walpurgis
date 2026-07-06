"""
Strategy A: RMS-spike interrupt detection during TTS playback.
While paplay outputs to the speaker, the camera mic picks up the echo.
Dale's voice will produce a significantly higher RMS spike than the echo alone.
Test: what RMS ratio separates "Dale speaking over TTS" from "echo only"?
"""
import sys, os, subprocess, math, array, time
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# Measure baseline echo RMS by playing TTS and sampling the mic simultaneously
WAV = "/tmp/walpurgis_interrupt_test.wav"
SINK = "alsa_output.pci-0000_c4_00.6.analog-stereo"
STREAM_URL = "rtsp://localhost:8554/reolink_cam"

def sample_rms(seconds=2):
    proc = subprocess.Popen([
        "ffmpeg", "-fflags", "nobuffer", "-rtsp_transport", "tcp",
        "-i", STREAM_URL,
        "-vn", "-acodec", "pcm_s16le", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"
    ], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    rms_list = []
    for _ in range(int(seconds * 1000 / 30)):
        data = proc.stdout.read(960)
        if len(data) < 960: break
        s = array.array('h', data)
        rms_list.append(math.sqrt(sum(x*x for x in s)/len(s)))
    proc.kill(); proc.wait()
    return rms_list

# Step 1: baseline silence RMS
print("Measuring silence baseline (2s)...")
silence_rms = sample_rms(2)
baseline = sum(silence_rms)/len(silence_rms) if silence_rms else 15
print(f"  Silence baseline RMS: {baseline:.1f}")

# Step 2: generate a TTS sample to play
try:
    import asyncio, edge_tts
    async def _gen():
        await edge_tts.Communicate(
            "Alright, here is something interesting. Wellington is the windiest capital city on Earth.",
            "en-US-AvaNeural"
        ).save("/tmp/interrupt_test.mp3")
    asyncio.run(_gen())
    subprocess.run(["ffmpeg", "-y", "-i", "/tmp/interrupt_test.mp3",
                    "-acodec", "pcm_s16le", "-ac", "1", "-ar", "22050", WAV],
                   capture_output=True)
except Exception as e:
    print(f"TTS gen failed: {e}"); sys.exit(1)

# Step 3: play TTS and measure echo RMS on mic simultaneously
print("Measuring echo RMS while TTS plays (say nothing)...")
play_proc = subprocess.Popen(["paplay", "-d", SINK, WAV])
time.sleep(0.3)  # let playback start
echo_rms = sample_rms(2)
play_proc.wait()
echo_level = sum(echo_rms)/len(echo_rms) if echo_rms else baseline
echo_peak  = max(echo_rms) if echo_rms else baseline
print(f"  Echo RMS during TTS: avg={echo_level:.1f}  peak={echo_peak:.1f}")
print(f"  Echo amplification vs silence: {echo_level/baseline:.1f}x")

# Conclusion
interrupt_threshold = echo_peak * 2.5
print(f"\nRECOMMENDATION:")
print(f"  Interrupt threshold = {interrupt_threshold:.0f} RMS")
print(f"  (2.5x peak echo — Dale speaking close to camera should exceed this)")
print(f"  False positive risk: LOW if Dale is within 2m of camera")
sys.exit(0)
