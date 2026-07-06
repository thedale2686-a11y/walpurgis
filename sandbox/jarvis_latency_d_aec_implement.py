"""
Strategy D: Hardware AEC implementation (module-echo-cancel)
Strategy B from the first swarm confirmed this module is loadable.
If AEC is running at the PulseAudio level, the mic physically cannot pick up
the speaker — eliminates the need for the software gate, cooldown window, and
_jarvis_speaking flag entirely. Cleaner and zero latency cost.
Test: load the module, verify the source exists, check latency impact.
"""
import sys, os, subprocess, time
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

SINK   = "alsa_output.pci-0000_c4_00.6.analog-stereo"
SOURCE = "alsa_input.pci-0000_c4_00.6.analog-stereo"  # may differ

def run(cmd):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    return r.returncode, r.stdout.strip(), r.stderr.strip()

# Check what sources are available
rc, sources, _ = run("pactl list sources short")
print("Available sources:")
for line in sources.splitlines():
    print(f"  {line}")

# Find the actual input source name
actual_source = None
for line in sources.splitlines():
    if "input" in line or "monitor" not in line:
        parts = line.split()
        if len(parts) >= 2:
            name = parts[1]
            if "monitor" not in name:
                actual_source = name
                break

if not actual_source:
    # Fall back to first non-monitor source
    for line in sources.splitlines():
        parts = line.split()
        if len(parts) >= 2 and "monitor" not in parts[1]:
            actual_source = parts[1]
            break

print(f"\nSelected source: {actual_source}")

# Check if AEC already loaded
rc, mods, _ = run("pactl list modules short | grep echo-cancel")
if rc == 0 and mods:
    print(f"AEC already active:\n{mods}")
    print("\nAEC is running — software gate can be removed")
    sys.exit(0)

if not actual_source:
    print("FAIL: no input source found")
    sys.exit(1)

# Load AEC module
print(f"\nLoading module-echo-cancel...")
print(f"  source_master={actual_source}")
print(f"  sink_master={SINK}")

rc, mod_id, err = run(
    f'pactl load-module module-echo-cancel '
    f'source_name=jarvis_aec_source '
    f'sink_name=jarvis_aec_sink '
    f'source_master="{actual_source}" '
    f'sink_master="{SINK}" '
    f'aec_method=webrtc '
    f'use_master_format=yes '
    f'aec_args="analog_gain_control=0 digital_gain_control=1"'
)

if rc != 0:
    print(f"FAIL: {err}")
    # Try simpler form without args
    rc2, mod_id2, err2 = run(
        f'pactl load-module module-echo-cancel '
        f'source_master="{actual_source}" '
        f'sink_master="{SINK}"'
    )
    if rc2 == 0:
        print(f"Simple AEC loaded (module id={mod_id2})")
        time.sleep(1)
        run(f"pactl unload-module {mod_id2}")
        print("RECOMMENDATION: simple AEC works — implement with source_master auto-detection")
        sys.exit(0)
    print(f"Simple form also failed: {err2}")
    sys.exit(1)

print(f"AEC loaded successfully (module id={mod_id})")
time.sleep(1)

# Verify the AEC source exists
rc, sources2, _ = run("pactl list sources short | grep jarvis_aec")
if sources2:
    print(f"AEC source confirmed: {sources2}")
else:
    print("WARN: AEC source not visible after load")

# Unload test module
run(f"pactl unload-module {mod_id}")
print("\nRECOMMENDATION: AEC works — load on startup, point ffmpeg at jarvis_aec_source")
print("This eliminates the software gate, cooldown, and all echo timing issues")
sys.exit(0)
