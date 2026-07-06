"""
Strategy B: PulseAudio Echo Cancellation (AEC) availability check
If module-echo-cancel can be loaded, hardware AEC eliminates the need for
the software gate entirely — the mic physically won't pick up the speaker.
This is the cleanest possible fix.
"""
import sys, os, subprocess
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

LOCAL_SINK = "alsa_output.pci-0000_c4_00.6.analog-stereo"

def run(cmd):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    return r.returncode, r.stdout.strip(), r.stderr.strip()

# Check if module-echo-cancel is already loaded
rc, out, _ = run("pactl list modules short | grep echo-cancel")
if rc == 0 and out:
    print(f"AEC already loaded:\n{out}")
    sys.exit(0)

# Try loading it
rc, out, err = run(
    f'pactl load-module module-echo-cancel '
    f'source_name=aec_source '
    f'sink_name=aec_sink '
    f'aec_method=webrtc '
    f'source_master="{LOCAL_SINK.replace("output", "input")}" '
    f'sink_master="{LOCAL_SINK}"'
)
if rc != 0:
    # Try simpler form — just check if the module exists
    rc2, out2, err2 = run("pactl load-module module-echo-cancel 2>&1 | head -5")
    print(f"AEC load failed: {err}\nSimple test: {out2}")
    # Check if webrtc is available
    rc3, out3, _ = run("pulseaudio --dump-modules | grep echo")
    print(f"Available echo modules: {out3 or '(none)'}")
    sys.exit(1)

# Unload the test module
run(f"pactl unload-module {out}")
print(f"AEC module-echo-cancel available and loadable — hardware AEC is viable")
sys.exit(0)
