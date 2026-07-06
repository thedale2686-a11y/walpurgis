"""
Strategy C: Sentence-streaming TTS pipeline
agy returns a full paragraph. Currently: wait for full response → TTS whole thing → play.
Alternative: split response on sentence boundaries → TTS first sentence → play it
while TTS-ing the second sentence concurrently.
Time-to-first-audio drops from (gen_all + play_all) to just (gen_sentence_1).
Test: measure how much of a typical agy response is in sentence 1 vs the rest.
"""
import sys, os, re, time, json, threading, queue, subprocess, tempfile
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# Typical agy responses observed in logs
SAMPLE_RESPONSES = [
    "Alright. What's up.",
    "Antigravity. Core Orchestration Instance. That's me.",
    "It's 11:31 AM in Phoenix. Something interesting about Wellington, New Zealand? Beyond the wonky sunset times, it's the windiest capital city on Earth. The Cook Strait funnels Antarctic air straight into the harbour. People literally get blown off their feet on Lambton Quay.",
    "Alright. Phoenix time is 9:31 PM. No waiting.",
    "Corey. State your goddamn business. What's the next directive?",
]

def split_sentences(text):
    """Split on sentence boundaries, keeping short responses whole."""
    text = re.sub(r'```[\s\S]*?```', '', text).strip()
    sentences = re.split(r'(?<=[.!?])\s+', text)
    return [s.strip() for s in sentences if s.strip()]

# Benchmark: current approach (full text) vs streaming (sentence by sentence)
print("── Sentence split analysis ─────────────────────")
for resp in SAMPLE_RESPONSES:
    sentences = split_sentences(resp)
    first = sentences[0] if sentences else resp
    pct_first = len(first) / len(resp) * 100
    print(f"  [{len(resp):3d}c → {len(sentences)} sentences]  first={pct_first:.0f}% of text  '{first[:50]}...' " if len(first)>50 else f"  [{len(resp):3d}c → {len(sentences)} sentences]  first={pct_first:.0f}% of text  '{first}'")

# Now test if edge-tts can generate just the first sentence quickly
try:
    import asyncio, edge_tts

    VOICE = "en-US-AvaNeural"
    WAV   = "/tmp/walpurgis_stream_test.wav"

    async def tts_sentence(text, outfile):
        mp3 = outfile.replace(".wav", ".mp3")
        await edge_tts.Communicate(text, VOICE).save(mp3)
        subprocess.run(["ffmpeg", "-y", "-i", mp3, "-acodec", "pcm_s16le",
                        "-ac", "1", "-ar", "22050", outfile], capture_output=True)
        return os.path.getsize(outfile) if os.path.exists(outfile) else 0

    long_resp = SAMPLE_RESPONSES[2]  # longest sample
    sentences = split_sentences(long_resp)

    t0 = time.perf_counter()
    asyncio.run(tts_sentence(long_resp, WAV))
    t_full = time.perf_counter() - t0

    t0 = time.perf_counter()
    asyncio.run(tts_sentence(sentences[0], WAV))
    t_first = time.perf_counter() - t0

    print(f"\n── TTS timing (long response) ─────────────────")
    print(f"  Full text ({len(long_resp)}c):       {t_full:.2f}s to ready")
    print(f"  First sentence ({len(sentences[0])}c): {t_first:.2f}s to ready (first audio)")
    saved = t_full - t_first
    print(f"  Time to first audio: -{saved:.2f}s faster with streaming")

    if saved > 0.5:
        print("\nRECOMMENDATION: implement sentence-streaming TTS — significant latency reduction")
        sys.exit(0)
    else:
        print("\nSavings marginal for short responses — streaming adds complexity without benefit")
        sys.exit(1)

except Exception as e:
    print(f"FAIL: {e}")
    sys.exit(1)
