"""
Strategy: Wake word reliability check
Tests that common Vosk mishearings of "robot" are covered by WAKE_PHRASES.
Pulls observed transcriptions from the journal and scores coverage.
"""
import sys, os, subprocess
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

WAKE_PHRASES = [
    "hey robot", "yo robot", "robot wake up", "wake up robot", "robot",
]

# Pull every [Wake] Heard line from the last 24 hours
result = subprocess.run(
    ["journalctl", "--user", "-u", "voice_assistant_reolink.service",
     "--since", "24 hours ago", "--no-pager", "-o", "cat"],
    capture_output=True, text=True
)

heard_lines = [l for l in result.stdout.splitlines() if "[Wake] Heard:" in l]
transcriptions = []
for line in heard_lines:
    try:
        text = line.split('[Wake] Heard: "')[1].rstrip('"')
        transcriptions.append(text)
    except:
        pass

if not transcriptions:
    print("No [Wake] Heard entries found in journal — cannot score coverage")
    print("System may not be detecting any speech at all")
    sys.exit(1)

print(f"Analysing {len(transcriptions)} observed transcriptions:\n")

matched   = []
unmatched = []
for t in transcriptions:
    if any(p in t for p in WAKE_PHRASES):
        matched.append(t)
    else:
        unmatched.append(t)

coverage = len(matched) / len(transcriptions) * 100
print(f"Coverage: {len(matched)}/{len(transcriptions)} ({coverage:.0f}%) matched a wake phrase")

if unmatched:
    from collections import Counter
    counts = Counter(unmatched)
    print(f"\nUnmatched transcriptions (missed triggers):")
    for text, n in counts.most_common(10):
        print(f"  {n:2}x  {text!r}")
    print(f"\nRECOMMENDATION: add these to WAKE_PHRASES:")
    # Only suggest ones that plausibly are "robot" mishearings
    robot_phonemes = set("robot ro bot rot ob")
    suggestions = [t for t in counts if any(p in t for p in ["rob", "ro ", "bot", "ot ", "ob"])]
    for s in suggestions[:5]:
        print(f'  "{s}"')
else:
    print("All observed transcriptions match a wake phrase")

if coverage >= 80:
    print(f"\nOK: {coverage:.0f}% coverage is acceptable")
    sys.exit(0)
else:
    print(f"\nFAIL: {coverage:.0f}% coverage is too low — wake word will feel unreliable")
    sys.exit(1)
