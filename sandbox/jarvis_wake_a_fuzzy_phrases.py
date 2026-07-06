"""
Strategy A: Fuzzy wake phrase matching
Add known Vosk mishearings of "jarvis" to WAKE_PHRASES so the current
word-in-heard check catches them. Test against observed transcriptions.
"""
import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# Observed Vosk mishearings of "jarvis" (from live logs: "jim", "this")
# Plus phonetic neighbors the small model commonly outputs
FUZZY_PHRASES = [
    "hey jarvis", "jarvis wake up", "wake up jarvis", "yo jarvis",
    "jarvis", "activate jarvis", "jarvis online",
    # Vosk mishearings (phonetic neighbors of "jarvis")
    "jim", "jarvice", "jarvis's", "jar", "service", "jervis",
    "davis", "travis", "marvis", "harvest",
]

# Simulate what was heard vs what we'd catch
test_cases = [
    ("jim",       True),   # observed — should catch
    ("this",      False),  # "this" is too generic — too many false positives
    ("jarvis",    True),
    ("hey jarvis", True),
    ("hey jim",   True),   # "hey jarvis" → "hey jim"
    ("travis",    True),   # phonetic neighbor
    ("hello",     False),  # should NOT trigger
    ("yes",       False),
    ("the",       False),
]

tp = fp = tn = fn = 0
for heard, should_trigger in test_cases:
    triggered = any(p in heard for p in FUZZY_PHRASES)
    if triggered and should_trigger:     tp += 1
    elif triggered and not should_trigger: fp += 1
    elif not triggered and not should_trigger: tn += 1
    else: fn += 1
    mark = "✓" if (triggered == should_trigger) else "✗"
    print(f"  {mark} heard={heard!r:20} trigger={triggered} expected={should_trigger}")

precision = tp/(tp+fp) if (tp+fp) else 0
recall    = tp/(tp+fn) if (tp+fn) else 0
print(f"\nTP={tp} FP={fp} TN={tn} FN={fn}")
print(f"Precision={precision:.0%}  Recall={recall:.0%}")

# "this" causes FP — too risky to include
if fp > 0:
    print(f"WARN: {fp} false positive(s) — avoid adding overly generic words")
if recall < 0.8:
    print("FAIL: recall too low to be useful")
    sys.exit(1)

print("OK: fuzzy phrase list catches common mishearings with acceptable FP rate")
sys.exit(0)
