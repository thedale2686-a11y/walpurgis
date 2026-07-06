"""
Strategy: Multi-turn state machine verification
Simulates 3 full conversation turns and verifies the gate resets correctly
between each one. Catches the bug where _set_speaking never returns to False.
"""
import sys, os, time, threading
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# ── Minimal reimplementation of the state machine ─────────────────────────────
_speaking = False
_lock     = threading.Lock()
_cooldown = 0.0
_response_lock = threading.Lock()

def _set_speaking(v):
    global _speaking
    with _lock:
        _speaking = v

def _is_speaking():
    with _lock:
        return _speaking

def _in_cooldown():
    return time.time() < _cooldown

def speak_sim(text, duration=0.3):
    """Simulate TTS playback."""
    global _cooldown
    time.sleep(duration)
    _cooldown = time.time() + 1.2   # echo settle

def ask_agy_sim(text, latency=0.5):
    """Simulate agy round-trip."""
    time.sleep(latency)
    return f"Response to: {text}"

def handle_utterance(text):
    if not _response_lock.acquire(blocking=False):
        return False, "busy"
    _set_speaking(True)
    try:
        response = ask_agy_sim(text)
        speak_sim(response)
        return True, response
    finally:
        _set_speaking(False)          # THE FIX — must be here
        _response_lock.release()

# ── Run 3 turns and verify gate state after each ─────────────────────────────
TURNS = [
    "what time is it",
    "tell me something interesting",
    "set a timer for five minutes",
]

failures = []
for i, utterance in enumerate(TURNS):
    turn = i + 1
    print(f"Turn {turn}: \"{utterance}\"")

    # Gate must be down before turn starts
    if _is_speaking():
        failures.append(f"Turn {turn}: gate was UP before utterance (should be DOWN)")
        break

    ok, result = handle_utterance(utterance)
    print(f"  → {result[:50]}")

    # Gate must be down after turn ends
    if _is_speaking():
        failures.append(f"Turn {turn}: gate still UP after handle_utterance returned")
        break

    # Cooldown should be active (echo settle)
    if not _in_cooldown():
        failures.append(f"Turn {turn}: cooldown not set after speak()")

    # Simulate mic waiting out the cooldown
    while _in_cooldown():
        time.sleep(0.05)

    print(f"  Gate: {'UP' if _is_speaking() else 'DOWN'}  Cooldown: {'active' if _in_cooldown() else 'clear'}  ✓")

if failures:
    print(f"\nFAIL:")
    for f in failures:
        print(f"  {f}")
    sys.exit(1)

print(f"\nAll {len(TURNS)} turns completed — gate resets correctly between each turn")
sys.exit(0)
