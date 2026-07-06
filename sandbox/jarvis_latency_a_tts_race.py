"""
Strategy A: TTS engine speed race
Benchmark edge-tts vs piper vs spd-say for time-to-first-audio.
The full pipeline is: generate → ffmpeg convert → paplay.
Whichever is fastest should be PRIMARY, not fallback.
"""
import sys, os, time, subprocess, tempfile
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

TEST_TEXT = "Alright, I'm listening. What do you need?"
MP3  = "/tmp/walpurgis_tts_test.mp3"
WAV  = "/tmp/walpurgis_tts_test.wav"
SINK = "alsa_output.pci-0000_c4_00.6.analog-stereo"

results = {}

# ── edge-tts ──────────────────────────────────────────────────────────────────
try:
    import asyncio, edge_tts
    t0 = time.perf_counter()
    async def _gen():
        await edge_tts.Communicate(TEST_TEXT, "en-US-AvaNeural").save(MP3)
    asyncio.run(_gen())
    t_generate = time.perf_counter() - t0

    t1 = time.perf_counter()
    subprocess.run(["ffmpeg", "-y", "-i", MP3, "-acodec", "pcm_s16le",
                    "-ac", "1", "-ar", "22050", WAV], capture_output=True)
    t_convert = time.perf_counter() - t1

    size = os.path.getsize(WAV) if os.path.exists(WAV) else 0
    duration = size / (22050 * 2) if size else 0

    results["edge-tts"] = {
        "generate_s": round(t_generate, 2),
        "convert_s":  round(t_convert, 2),
        "total_s":    round(t_generate + t_convert, 2),
        "audio_s":    round(duration, 2),
    }
except Exception as e:
    results["edge-tts"] = {"error": str(e)}

# ── piper ─────────────────────────────────────────────────────────────────────
try:
    import wave
    from piper.voice import PiperVoice
    model = "/home/dale/model/en_US-lessac-medium.onnx"
    if not os.path.exists(model):
        model = model.replace("medium", "low")
    if os.path.exists(model):
        voice = PiperVoice.load(model)
        t0 = time.perf_counter()
        with wave.open(WAV, "wb") as wf:
            voice.synthesize_wav(TEST_TEXT, wf)
        t_generate = time.perf_counter() - t0
        size = os.path.getsize(WAV)
        with wave.open(WAV) as wf:
            duration = wf.getnframes() / wf.getframerate()
        results["piper"] = {
            "generate_s": round(t_generate, 2),
            "convert_s":  0,
            "total_s":    round(t_generate, 2),
            "audio_s":    round(duration, 2),
        }
    else:
        results["piper"] = {"error": "model not found"}
except Exception as e:
    results["piper"] = {"error": str(e)}

# ── Report ────────────────────────────────────────────────────────────────────
print("\n── TTS Speed Race ──────────────────────────────")
best_engine = None
best_time   = float("inf")
for engine, r in results.items():
    if "error" in r:
        print(f"  {engine:12} ERROR: {r['error']}")
        continue
    lag = r["total_s"]
    rtf = lag / r["audio_s"] if r["audio_s"] else 999
    print(f"  {engine:12} gen={r['generate_s']:.2f}s  conv={r['convert_s']:.2f}s  "
          f"total={lag:.2f}s  audio={r['audio_s']:.1f}s  RTF={rtf:.2f}x")
    if lag < best_time:
        best_time   = lag
        best_engine = engine

if not best_engine:
    print("FAIL: no TTS engine worked")
    sys.exit(1)

print(f"\nWINNER: {best_engine} ({best_time:.2f}s to ready)")
print(f"RECOMMENDATION: use {best_engine} as primary TTS")
sys.exit(0)
