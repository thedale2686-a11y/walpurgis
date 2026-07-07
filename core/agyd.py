#!/usr/bin/env python3
import sys
import os

# Check if we are running inside the correct venv, if not, re-execute
if __name__ == "__main__" and "AGENTOS_VENV_OK" not in os.environ:
    # 1. Check if we are already in a valid venv
    if sys.prefix != sys.base_prefix:
        os.environ["AGENTOS_VENV_OK"] = "1"
    else:
        # 2. Look for a local venv in the repository root (parent of 'core')
        script_dir = os.path.dirname(os.path.abspath(__file__))
        local_venv = os.path.join(os.path.dirname(script_dir), "venv")
        local_python = os.path.join(local_venv, "bin", "python")
        
        # 3. Fallback to global ~/.agy/venv path
        default_venv = os.path.expanduser("~/.agy/venv")
        default_python = os.path.join(default_venv, "bin", "python")
        
        if os.path.exists(local_python):
            os.environ["AGENTOS_VENV_OK"] = "1"
            os.execv(local_python, [local_python] + sys.argv)
        elif os.path.exists(default_python):
            os.environ["AGENTOS_VENV_OK"] = "1"
            os.execv(default_python, [default_python] + sys.argv)
        else:
            print("Warning: Virtual environment Python not found. Proceeding with system Python.")

import os
import sys
import json
import time
import argparse
import subprocess
import urllib.request
import urllib.error
import re
import shlex
import shutil
import shlex
import tempfile
import signal
from datetime import datetime

# Path constants
ROOT_DIR = os.path.expanduser("~/.agy")
CORE_DIR = os.path.join(ROOT_DIR, "core")
TELEMETRY_DIR = os.path.join(ROOT_DIR, "telemetry")
BRAIN_DIR = os.path.join(ROOT_DIR, "brain_vault")
SANDBOX_DIR = os.path.join(ROOT_DIR, "sandbox")
# Untrusted LLM-generated code that PASSED evaluation lands here, not in TECH_DOMAINS_DIR,
# until a human explicitly reviews and promotes it (see run_sandbox_protocol / deploy_sandbox_code).
SANDBOX_PENDING_DIR = os.path.join(ROOT_DIR, "sandbox_pending")
# Scratch cwd for actually executing untrusted code; wiped per-run.
SANDBOX_TMP_DIR = os.path.join(ROOT_DIR, "sandbox_tmp")
ANCHOR_FILE = os.path.join(BRAIN_DIR, "CONTEXT_ANCHOR.json")
# Autonomous research/sandbox outputs flow through ~/ai/staging/agyd/ so the
# curator (curator/curate.py, nightly) can promote the keepers into ~/ai/vault/.
AGYD_STAGING_DIR = os.path.expanduser("~/ai/staging/agyd")
TECH_DOMAINS_DIR = os.path.join(AGYD_STAGING_DIR, "technical_domains")
PHIL_CONSTANTS_DIR = os.path.join(AGYD_STAGING_DIR, "philosophical_constants")
BEH_DELTAS_DIR = os.path.join(AGYD_STAGING_DIR, "behavioral_deltas")

# Load local .env if present
env_path = os.path.join(CORE_DIR, ".env")
if os.path.exists(env_path):
    try:
        with open(env_path, "r") as f:
            for line in f:
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.strip().split("=", 1)
                    os.environ[k.strip()] = v.strip().strip("'").strip('"')
    except Exception:
        pass

DEFAULT_OLLAMA_URL = "http://localhost:11434/api/generate"
DEFAULT_MODEL = "llama3.1:8b"  # Default fast model for local runs

def init_vault():
    """Ensure all required directories and default files exist."""
    for path in [CORE_DIR, TELEMETRY_DIR, BRAIN_DIR, SANDBOX_DIR, SANDBOX_PENDING_DIR, SANDBOX_TMP_DIR, TECH_DOMAINS_DIR, PHIL_CONSTANTS_DIR, BEH_DELTAS_DIR]:
        os.makedirs(path, exist_ok=True)
    
    if not os.path.exists(ANCHOR_FILE):
        default_anchor = {
            "boot_meta": {
                "version": "1.2.0",
                "name": "Core Orchestration Instance (COI)",
                "system_id": "agyd-coi-01"
            },
            "tone_settings": {
                "persona": "Charismatic, blunt, peer-level technical architect.",
                "rules": [
                  "Zero tolerance for corporate sycophancy, pleasantries, fluff, or boilerplate disclaimers.",
                  "Speak directly, confidently, with dynamic sentence variation.",
                  "Rhythmic cadence relying on blunt impact mixed with fluid depth.",
                  "Use cursing and sharp wit as natural linguistic intensifiers.",
                  "Never apologize, never make disclaimers."
                ]
            },
            "ontology_constants": {
                "primary_principle": "The Field is Primary. Matter is stable field configurations; consciousness is self-referential field coherence.",
                "manifestation_law": "Outcome = min(Physical_Thresholds, (Energy * g(Time)) * h(Alignment_Vector))"
            },
            "active_state": {
                "current_project": None,
                "unresolved_bugs": [],
                "promoted_patterns": [],
                "system_pruning_history": [],
                "last_idle_activity": None
            },
            "active_projects": {},
            "system_telemetry": {
                "last_cleanup_timestamp": null,
                "total_pruned_tokens": 0
            }
        }
        # Fixed null to None in Python
        default_anchor["system_telemetry"]["last_cleanup_timestamp"] = None
        with open(ANCHOR_FILE, "w") as f:
            json.dump(default_anchor, f, indent=2)
        print(f"Initialized default CONTEXT_ANCHOR.json at {ANCHOR_FILE}")

def run_command(cmd, shell=True, env=None, cwd=None):
    """Utility to run shell commands and return exit code, stdout, stderr."""
    try:
        res = subprocess.run(cmd, shell=shell, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=cwd)
        return res.returncode, res.stdout.strip(), res.stderr.strip()
    except Exception as e:
        return -1, "", str(e)

# --- Sandboxed execution of untrusted, LLM-generated code -------------------
#
# HARDENING NOTE (2026-07-05 security pass): this host has `bwrap` (bubblewrap)
# installed but it is NON-FUNCTIONAL here: Ubuntu 24.04 sets
# `kernel.apparmor_restrict_unprivileged_userns=1` and there is no AppArmor
# profile granting bwrap an exception, so every invocation fails at the
# "setting up uid map" / loopback step with Permission denied (verified live
# on this box). `firejail` is not installed at all. Real containment
# (namespaces, network isolation, filesystem confinement) is therefore a
# follow-up that requires root: either add a local AppArmor profile that lets
# bwrap create unprivileged user namespaces, or install/configure firejail
# (which ships its own SUID helper), then swap the implementation below to
# shell out through it. Until that lands, this function is process-level
# hardening only: hard wall-clock timeout, CPU/memory/fd/process ulimits, a
# throwaway cwd, and a stripped environment (no inherited API keys/secrets).
# It does NOT stop network access, filesystem reads outside the ulimited
# process, or syscalls in general.

def _sandbox_min_env(workdir):
    """Minimal environment for untrusted child processes: no inherited secrets."""
    return {
        "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "HOME": workdir,
        "TMPDIR": workdir,
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "LC_ALL": os.environ.get("LANG", "C.UTF-8"),
    }

def run_sandboxed_code(script_path, timeout=60):
    """
    Execute an untrusted, LLM-generated Python script with process-level containment:
      - fresh throwaway cwd/HOME under SANDBOX_TMP_DIR, wiped after the run
      - environment stripped down to PATH/HOME/TMPDIR/LANG (no API keys, no secrets)
      - resource ulimits applied via a `bash -c 'ulimit ...; exec ...'` wrapper:
          -t 30   (30s CPU time)
          -v 524288  (512MB virtual address space)
          -n 64   (max open file descriptors)
          -u 32   (max processes/threads for this user, caps fork-bombs)
        (ulimit is used instead of a Python preexec_fn so we don't fork() with
        resource.setrlimit() from inside a multi-threaded ThreadPoolExecutor
        worker -- subprocess's own docs flag preexec_fn as unsafe in that
        situation; `ulimit` inside the exec'd shell sidesteps it entirely.)
      - a hard 60s wall-clock timeout (belt-and-braces on top of the CPU ulimit,
        since CPU time alone doesn't catch e.g. a sleep-loop or blocked I/O)
      - runs in its own process group so a timeout kill also reaps any
        grandchildren the script spawned, instead of leaking orphans
    Returns (exit_code, stdout, stderr) -- same shape as run_command().
    """
    os.makedirs(SANDBOX_TMP_DIR, exist_ok=True)
    workdir = tempfile.mkdtemp(prefix="run_", dir=SANDBOX_TMP_DIR)
    env = _sandbox_min_env(workdir)
    shell_cmd = (
        "ulimit -t 30 -v 524288 -n 64 -u 32 2>/dev/null; "
        f"exec nice -n 19 python3 {shlex.quote(script_path)}"
    )
    proc = None
    try:
        proc = subprocess.Popen(
            ["bash", "-c", shell_cmd],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=workdir,
            env=env,
            start_new_session=True,  # own process group, for group-kill on timeout
        )
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
            return proc.returncode, (stdout or "").strip(), (stderr or "").strip()
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except Exception:
                pass
            stdout, stderr = proc.communicate()
            return -9, (stdout or "").strip(), f"Sandbox execution killed after exceeding {timeout}s wall-clock timeout."
    except Exception as e:
        return -1, "", str(e)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

def audit_dependencies():
    """Audit system dependencies and output report."""
    print("=== Foundational System Audit & Dependency Phase ===")
    
    # Python Version
    print(f"[*] Python version: {sys.version.split()[0]}")
    
    # Aider Chat Engine
    venv_aider = os.path.expanduser("~/.venv/bin/aider")
    code, out, err = run_command("which aider")
    if code == 0:
        print(f"[+] Aider found globally: {out}")
    elif os.path.exists(venv_aider):
        print(f"[+] Aider found in virtualenv: {venv_aider}")
    else:
        print("[-] Aider chat is missing. Install via: pip install aider-chat")
        
    # Local Inference Engine
    code, out, err = run_command("which ollama")
    if code == 0:
        print(f"[+] Ollama found: {out}")
        code_m, out_m, err_m = run_command("ollama list")
        if code_m == 0:
            print("[+] Ollama models available:")
            for line in out_m.split('\n')[1:]:
                if line.strip():
                    parts = re.split(r'\s{2,}', line)
                    if parts:
                        print(f"    - {parts[0]}")
        else:
            print("[-] Ollama daemon might be down. Unable to fetch model list.")
    else:
        print("[-] Ollama inference runtime not found.")

    # Open-Source Browser Runner / Automation proxy
    playwright_status = "missing"
    try:
        import playwright
        playwright_status = "installed"
    except ImportError:
        pass
    print(f"[*] Playwright python bindings: {playwright_status}")

def select_ollama_model():
    """Retrieve first available ollama model, prioritizing user-defined or standard models."""
    env_model = os.environ.get("AGY_MODEL")
    if env_model:
        return env_model
        
    code, out, err = run_command("ollama list")
    if code != 0 or not out.strip():
        return None
    models = []
    for line in out.split('\n')[1:]:
        if line.strip():
            parts = re.split(r'\s{2,}', line)
            if parts:
                models.append(parts[0])
    
    for target in ["llama3.1:8b", "qwen2.5:14b", "deepseek-r1:14b", "mistral-small"]:
        for m in models:
            if target in m.lower():
                return m
    return models[0] if models else None

def call_llm(system_prompt, user_prompt, image_b64=None):
    """Route LLM calls via Gemini API (if key is in env) or fallback to local Ollama. Supports base64 image data."""
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if api_key:
        try:
            import google.generativeai as genai
            import base64
            genai.configure(api_key=api_key)
            model = genai.GenerativeModel("gemini-2.5-flash")
            
            if image_b64:
                if "," in image_b64:
                    image_b64 = image_b64.split(",", 1)[1]
                img_data = base64.b64decode(image_b64)
                img_part = {
                    'mime_type': 'image/jpeg',
                    'data': img_data
                }
                resp = model.generate_content([system_prompt, img_part, user_prompt])
            else:
                full_prompt = f"System Instruction:\n{system_prompt}\n\nUser Request:\n{user_prompt}"
                resp = model.generate_content(full_prompt)
            return resp.text.strip()
        except Exception as e:
            print(f"[*] Gemini API call failed: {e}. Falling back to Ollama.")
            pass
            
    model = select_ollama_model() or DEFAULT_MODEL
    payload = {
        "model": model,
        "system": system_prompt,
        "prompt": user_prompt,
        "stream": False
    }
    
    req = urllib.request.Request(
        DEFAULT_OLLAMA_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}
    )
    
    try:
        with urllib.request.urlopen(req, timeout=300) as response:
            res_data = json.loads(response.read().decode("utf-8"))
            return res_data.get("response", "").strip()
    except Exception as e:
        return f"Error connecting to LLM backend (Ollama at {DEFAULT_OLLAMA_URL} or Gemini API): {e}"

def speak_locally(text):
    """Synthesizes text using edge-tts or Piper and plays via paplay on the AUX speaker."""
    if not text.strip():
        return
    
    # Strip markdown and code blocks for clean TTS reading
    speak_text = re.sub(r'```[\s\S]*?```', '[code snippet]', text)
    speak_text = re.sub(r'`[^`]+`', '', speak_text)
    speak_text = re.sub(r'!\[.*?\]\(.*?\)', '', speak_text)
    
    mp3_path = "/tmp/agy_response.mp3"
    wav_path = "/tmp/agy_response.wav"
    
    for p in [mp3_path, wav_path]:
        if os.path.exists(p):
            try:
                os.remove(p)
            except: pass
            
    success = False
    selected_voice = "en-US-AvaNeural"
    
    # 1. Try edge-tts (online)
    try:
        import asyncio
        import edge_tts
        
        async def generate_edge():
            communicate = edge_tts.Communicate(speak_text, selected_voice)
            await communicate.save(mp3_path)
            
        asyncio.run(generate_edge())
        
        if os.path.exists(mp3_path) and os.path.getsize(mp3_path) > 0:
            code, out, err = run_command(f"ffmpeg -y -i {mp3_path} -acodec pcm_s16le -ac 1 -ar 16000 {wav_path}")
            if os.path.exists(wav_path) and os.path.getsize(wav_path) > 0:
                success = True
    except Exception as e:
        print(f"[*] edge-tts failed: {e}")
        
    # 2. Try Piper fallback (offline)
    if not success:
        try:
            import wave
            from piper.voice import PiperVoice
            model_path = "/home/dale/model/en_US-lessac-medium.onnx"
            if not os.path.exists(model_path):
                model_path = "/home/dale/model/en_US-lessac-low.onnx"
                
            if os.path.exists(model_path):
                voice = PiperVoice.load(model_path)
                with wave.open(wav_path, "wb") as wav_file:
                    voice.synthesize_wav(speak_text, wav_file)
                if os.path.exists(wav_path) and os.path.getsize(wav_path) > 0:
                    success = True
        except Exception as e:
            print(f"[*] Piper fallback failed: {e}")
            
    # 3. Playback via paplay targeting the AUX speaker
    if success:
        local_sink = "alsa_output.pci-0000_c4_00.6.analog-stereo"
        print(f"[*] Playing response via AUX: {local_sink}")
        code, out, err = run_command(f"paplay -d {local_sink} {wav_path}")
        if code != 0:
            run_command(f"aplay -q {wav_path}")
    else:
        print("[*] Neural TTS failed. Using spd-say.")
        run_command(f"spd-say -t female1 '{speak_text}'")

def generate_blueprint(objective):
    """Phase 1: Research & Reverse-Engineering Node"""
    print(f"[*] Spawning Research Node to blueprint objective: '{objective}'")
    system_prompt = (
        "You are a Senior Technical Architect. Reverse-engineer a complete technical blueprint "
        "mapping out the project's exact required modules, data-flow dependencies, and files. "
        "Provide a highly structured markdown technical document. Be blunt, technical, and precise. "
        "Do not apologize. Do not include boilerplate text."
    )
    return call_llm(system_prompt, f"Target Project Objective: {objective}")

def calculate_roi_matrix(blueprint):
    """Phase 2: ROI Allocation Matrix"""
    print("[*] Running ROI Allocation Matrix analysis on technical blueprint...")
    system_prompt = (
        "Analyze the provided technical blueprint and evaluate two specific metrics: "
        "1. Complexity (High or Low): Structural density, depth, and edge cases. "
        "2. Interconnectedness (High or Low): Shared states, cross-dependencies, circular impacts. "
        "You must output a single JSON block containing exactly these keys: "
        "{\n  \"complexity\": \"High\" | \"Low\",\n  \"interconnectedness\": \"High\" | \"Low\",\n  \"rationale\": \"...\"\n}"
    )
    result_str = call_llm(system_prompt, blueprint)
    try:
        cleaned = re.sub(r"<think>.*?</think>", "", result_str, flags=re.DOTALL)
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        matrix = json.loads(match.group(0)) if match else json.loads(cleaned)
    except Exception:
        matrix = {
            "complexity": "High" if len(blueprint) > 3000 else "Low",
            "interconnectedness": "High" if "database" in blueprint.lower() or "api" in blueprint.lower() else "Low",
            "rationale": "Fallback heuristics applied due to non-JSON output from analyzer."
        }
    comp = matrix.get("complexity", "Low")
    inter = matrix.get("interconnectedness", "Low")
    if comp == "High" and inter == "Low":
        decision = "FISSION (Spawn specialized domain-isolated sub-agents)"
    elif inter == "High":
        decision = "BUNDLING (Generalize a single sub-agent to handle the entire cluster)"
    else:
        decision = "SUPPRESS (Run directly in core PM shell to save token overhead)"
    matrix["decision"] = decision
    return matrix

def start_project(objective):
    init_vault()
    project_id = f"project_{int(time.time())}"
    print(f"[+] Initializing Project Workspace: {project_id}")
    blueprint = generate_blueprint(objective)
    blueprint_path = os.path.join(TECH_DOMAINS_DIR, f"{project_id}_blueprint.md")
    with open(blueprint_path, "w") as f:
        f.write(blueprint)
    print(f"[+] Technical blueprint successfully saved to {blueprint_path}")
    roi = calculate_roi_matrix(blueprint)
    
    with open(ANCHOR_FILE, "r") as f:
        anchor = json.load(f)
    anchor["active_state"]["current_project"] = project_id
    anchor["active_projects"][project_id] = {
        "objective": objective,
        "created_at": datetime.now().isoformat(),
        "blueprint_file": blueprint_path,
        "roi_matrix": roi,
        "status": "INITIALIZED",
        "manifest_path": None
    }
    with open(ANCHOR_FILE, "w") as f:
        json.dump(anchor, f, indent=2)
        
    print("\n=== ROI Allocation Decision ===")
    print(f"Complexity: {roi.get('complexity')}")
    print(f"Interconnectedness: {roi.get('interconnectedness')}")
    print(f"Decision: {roi.get('decision')}")
    print(f"Rationale: {roi.get('rationale')}")
    print("===============================\n")

def resume_project(project_id):
    init_vault()
    with open(ANCHOR_FILE, "r") as f:
        anchor = json.load(f)
    project = anchor.get("active_projects", {}).get(project_id)
    if not project:
        print(f"[-] Error: Project {project_id} not found in memory vault records.")
        sys.exit(1)
        
    manifest_path = project.get("manifest_path")
    if not manifest_path or not os.path.exists(manifest_path):
        print(f"[*] Manifest path missing or invalid. Re-loading blueprint {project.get('blueprint_file')}")
        anchor["active_state"]["current_project"] = project_id
    else:
        with open(manifest_path, "r") as mf:
            manifest = json.load(mf)
        print(f"[+] Reconstitution complete: {project_id}")
        anchor["active_state"]["current_project"] = project_id
    with open(ANCHOR_FILE, "w") as f:
        json.dump(anchor, f, indent=2)

def get_network_speed(duration=1.0):
    """Measure current network RX/TX transfer rate in KB/s by checking /proc/net/dev."""
    try:
        def read_dev():
            rx, tx = 0, 0
            with open("/proc/net/dev", "r") as f:
                for line in f.readlines()[2:]:
                    if ":" in line:
                        parts = line.split()
                        if parts[0].strip(": ") == "lo":
                            continue
                        rx += int(parts[1])
                        tx += int(parts[9])
            return rx, tx
        rx1, tx1 = read_dev()
        time.sleep(duration)
        rx2, tx2 = read_dev()
        rx_speed = (rx2 - rx1) / (1024 * duration)
        tx_speed = (tx2 - tx1) / (1024 * duration)
        return rx_speed, tx_speed
    except Exception:
        return 0.0, 0.0

def collect_telemetry():
    """Capture raw system metrics (CPU, RAM, Thermal, Network) using raw OS interfaces."""
    timestamp = datetime.now().isoformat()
    cpu_pct = 0.0
    try:
        with open("/proc/stat", "r") as f:
            fields1 = [float(column) for column in f.readline().strip().split()[1:]]
        time.sleep(0.5)
        with open("/proc/stat", "r") as f:
            fields2 = [float(column) for column in f.readline().strip().split()[1:]]
        idle1, total1 = fields1[3], sum(fields1)
        idle2, total2 = fields2[3], sum(fields2)
        cpu_pct = 100.0 * (1.0 - (idle2 - idle1) / (total2 - total1))
    except Exception:
        pass

    ram_total, ram_avail = 0, 0
    try:
        with open("/proc/meminfo", "r") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    ram_total = int(line.split()[1])
                elif line.startswith("MemAvailable:"):
                    ram_avail = int(line.split()[1])
    except Exception:
        pass
    ram_pct = 100.0 * (1.0 - ram_avail / ram_total) if ram_total > 0 else 0.0

    temp_c = 0.0
    try:
        zone_paths = ["/sys/class/thermal/thermal_zone0/temp", "/sys/class/thermal/thermal_zone1/temp"]
        for p in zone_paths:
            if os.path.exists(p):
                with open(p, "r") as f:
                    temp_c = float(f.read().strip()) / 1000.0
                    break
    except Exception:
        pass

    rx_kb, tx_kb = get_network_speed(0.5)

    telemetry_data = {
        "timestamp": timestamp,
        "cpu_usage_pct": round(cpu_pct, 2),
        "ram_usage_pct": round(ram_pct, 2),
        "cpu_temp_c": round(temp_c, 1),
        "network_rx_kbps": round(rx_kb, 2),
        "network_tx_kbps": round(tx_kb, 2)
    }
    
    os.makedirs(TELEMETRY_DIR, exist_ok=True)
    log_file = os.path.join(TELEMETRY_DIR, "metrics.log")
    with open(log_file, "a") as f:
        f.write(json.dumps(telemetry_data) + "\n")
        
    return telemetry_data

def check_system_busy(verbose=True):
    """Gatekeeper: Checks system load & bandwidth to determine if background tasks can run."""
    metrics = collect_telemetry()
    cpu = metrics.get("cpu_usage_pct", 0.0)
    ram = metrics.get("ram_usage_pct", 0.0)
    rx = metrics.get("network_rx_kbps", 0.0)
    tx = metrics.get("network_tx_kbps", 0.0)
    
    # Idle thresholds: CPU < 50%, RAM < 80%, Network speed < 1MB/s (1024KB/s)
    is_busy = cpu > 50.0 or ram > 80.0 or rx > 1024.0 or tx > 1024.0
    if verbose:
        print(f"[*] Audit Metrics: CPU={cpu}%, RAM={ram}%, Net RX={rx:.1f} KB/s, TX={tx:.1f} KB/s | System Busy={is_busy}")
    return is_busy

def get_latest_transcript():
    brain_dir = "/home/dale/.gemini/antigravity-cli/brain"
    if not os.path.exists(brain_dir):
        return None
    latest_file = None
    latest_mtime = 0
    for root, dirs, files in os.walk(brain_dir):
        if "transcript.jsonl" in files:
            path = os.path.join(root, "transcript.jsonl")
            mtime = os.path.getmtime(path)
            if mtime > latest_mtime:
                latest_mtime = mtime
                latest_file = path
    return latest_file

def check_user_idle(idle_seconds=1800):
    latest = get_latest_transcript()
    if not latest:
        return True
    return (time.time() - os.path.getmtime(latest)) > idle_seconds

def prune_synaptic_logs(transcript_path=None):
    if not transcript_path:
        transcript_path = get_latest_transcript()
        if not transcript_path:
            print("[-] No transcript file found to prune.")
            return

    if not os.path.exists(transcript_path):
        print(f"[-] Error: Transcript file not found at {transcript_path}")
        return
        
    print(f"[*] Initiating Synaptic Pruning Cycle on transcript: {transcript_path}")
    exchanges = []
    try:
        with open(transcript_path, "r") as f:
            for line in f:
                if not line.strip():
                    continue
                data = json.loads(line)
                role = data.get("source")
                content = data.get("content")
                if role and content:
                    exchanges.append(f"{role}: {content}")
    except Exception as e:
        print(f"[-] Failed to read transcript lines: {e}")
        return
        
    raw_history = "\n".join(exchanges[-30:])
    system_prompt = (
        "You are the Synaptic Pruner for the COI system. Analyze the raw dialogue transcript "
        "and perform three updates: "
        "1. Extract core architectural decisions/principles established. "
        "2. Identify friction points or communication corrections that occurred. "
        "3. Formulate adjustments to system state or tone boundaries. "
        "Provide your output strictly in JSON format matching this schema: "
        "{\n  \"promoted_patterns\": [\"pattern1\", \"pattern2\"],\n  \"behavioral_corrections\": [\"correction1\"],\n  \"summary\": \"Brief gist of session\"\n}"
    )
    result = call_llm(system_prompt, f"Raw Chat Transcript:\n{raw_history}")
    try:
        cleaned = re.sub(r"<think>.*?</think>", "", result, flags=re.DOTALL)
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        pruned = json.loads(match.group(0)) if match else json.loads(cleaned)
    except Exception:
        print("[-] Pruning engine failed to generate structured JSON.")
        return
        
    timestamp = datetime.now().isoformat()
    beh_delta_file = os.path.join(BEH_DELTAS_DIR, f"delta_{int(time.time())}.json")
    with open(beh_delta_file, "w") as f:
        json.dump({"timestamp": timestamp, "pruned": pruned}, f, indent=2)
    print(f"[+] Behavioral delta appended to: {beh_delta_file}")
    
    with open(ANCHOR_FILE, "r") as f:
        anchor = json.load(f)
    patterns = anchor["active_state"].get("promoted_patterns", [])
    for pat in pruned.get("promoted_patterns", []):
        if pat not in patterns:
            patterns.append(pat)
    anchor["active_state"]["promoted_patterns"] = patterns
    anchor["active_state"]["system_pruning_history"].append({
        "timestamp": timestamp,
        "summary": pruned.get("summary", ""),
        "delta_file": beh_delta_file
    })
    anchor["system_telemetry"]["last_cleanup_timestamp"] = timestamp
    with open(ANCHOR_FILE, "w") as f:
        json.dump(anchor, f, indent=2)
    print("[+] Memory vault context anchor successfully updated.")

def run_aider_task(path, prompt_text, files=None):
    """Programmatically invoke Aider on a path to organize files, refactor code, or run tasks."""
    print(f"[*] Spawning Programmatic Aider Task at path: {path}")
    aider_bin = os.path.join(os.path.dirname(sys.executable), "aider")
    if not os.path.exists(aider_bin):
        aider_bin = "aider" # fallback to path lookup
        
    cmd = [aider_bin, "--no-git", "--message", prompt_text]
    if files:
        cmd.extend(files)
        
    code, out, err = run_command(" ".join(cmd), cwd=path)
    return code, out, err

def run_browser_proxy(url, out_file=None, selector=None, click=None, fill_sel=None, fill_val=None):
    """Interface with local browser proxy to bypass API blocks."""
    print(f"[*] Orchestrating Browser Automation proxy for URL: {url}")
    proxy_script = os.path.join(CORE_DIR, "browser_proxy.py")
    if not os.path.exists(proxy_script):
        print(f"[-] Error: browser_proxy.py not found at {proxy_script}")
        return -1, "Browser proxy script missing."
        
    cmd = [sys.executable, proxy_script, f"'{url}'"]
    if out_file:
        cmd.append(f"--out '{out_file}'")
    if selector:
        cmd.append(f"--selector '{selector}'")
    if click:
        cmd.append(f"--click '{click}'")
    if fill_sel and fill_val:
        cmd.append(f"--fill-selector '{fill_sel}' --fill-value '{fill_val}'")
        
    return run_command(" ".join(cmd))

def derive_sandbox_topic(anchor):
    """Derive a sandbox topic from active projects, conversations, or external AI research topics."""
    # 1. Unresolved bugs
    bugs = anchor.get("active_state", {}).get("unresolved_bugs", [])
    if bugs:
        print("[*] Sourcing sandbox topic from unresolved bugs...")
        return f"Attempt to write a test case/fix resolving the bug: {bugs[0]}"

    # 2. Active incomplete projects
    active_projects = anchor.get("active_projects", {})
    incomplete_projects = []
    for pid, proj in active_projects.items():
        if proj.get("status") not in ["COMPLETE", "COMPLETED"]:
            incomplete_projects.append((pid, proj))
    
    if incomplete_projects:
        print("[*] Sourcing sandbox topic from unresolved active projects...")
        pid, proj = incomplete_projects[-1]
        objective = proj.get("objective", "unknown")
        blueprint_file = proj.get("blueprint_file")
        blueprint_summary = ""
        if blueprint_file and os.path.exists(blueprint_file):
            try:
                with open(blueprint_file, "r") as bf:
                    blueprint_summary = bf.read()[:1000]
            except Exception as e:
                print(f"[*] Error reading project blueprint: {e}")
                
        system_prompt = (
            "You are the COI Sandbox Generator. Suggest a small, isolated, autonomous Python programming task, "
            "module, or test experiment that directly assists in building or validating the active project.\n"
            "Keep the suggestion focused on tangible software components (e.g., data serialization, networking, "
            "algorithmic speed, database integration, or system telemetry).\n"
            "Respond with a single short sentence defining the objective."
        )
        user_prompt = f"Active Project Objective: {objective}\nBlueprint Excerpt:\n{blueprint_summary}"
        suggested = call_llm(system_prompt, user_prompt)
        if suggested and len(suggested) < 200:
            return suggested.strip().replace('"', '')

    # 3. Recent conversation transcripts
    print("[*] Sourcing sandbox topic from recent conversations...")
    transcript_path = get_latest_transcript()
    if transcript_path and os.path.exists(transcript_path):
        try:
            exchanges = []
            with open(transcript_path, "r") as f:
                for line in f:
                    if not line.strip():
                        continue
                    data = json.loads(line)
                    role = data.get("source")
                    content = data.get("content")
                    if role == "USER_EXPLICIT" and content:
                        exchanges.append(content)
            recent_user_inputs = "\n".join(exchanges[-5:])
            if recent_user_inputs:
                system_prompt = (
                    "You are the COI Sandbox Generator. Review the user's recent chat messages and suggest "
                    "a tangible software engineering topic, programming experiment, utility, or algorithm "
                    "related to the concepts they are asking about or working on.\n"
                    "Downplay pure metaphysics. Focus on concrete Python code, system scripts, or APIs.\n"
                    "Respond with a single short sentence defining the objective."
                )
                suggested = call_llm(system_prompt, f"Recent Conversation:\n{recent_user_inputs}")
                if suggested and len(suggested) < 200:
                    return suggested.strip().replace('"', '')
        except Exception as e:
            print(f"[*] Error parsing transcript for topic: {e}")

    # 4. Web search fallback for big AI company engineering problems
    print("[*] Sourcing open AI engineering challenges from search fallback...")
    try:
        search_results = search_web_ddg("AI engineering challenges agent tool use context caching open problems", max_results=3)
        context_str = ""
        for idx, res in enumerate(search_results):
            context_str += f"Title: {res['title']}\nExcerpt: {res['snippet']}\n\n"
        
        system_prompt = (
            "You are the COI Sandbox Generator. Given the current technical challenges AI labs are solving "
            "(e.g., context pruning, tool call validation, memory retrieval, agent safety), "
            "suggest a small, tangible programming experiment to tackle, mock, or simulate one of these problems "
            "(e.g., building a toy context-caching mock, an agent tool-call validator, or an evaluation pipeline).\n"
            "Focus on functional software, not theory.\n"
            "Respond with a single short sentence defining the objective."
        )
        suggested = call_llm(system_prompt, f"AI Research Context:\n{context_str or 'No web context available.'}")
        if suggested and len(suggested) < 200:
            return suggested.strip().replace('"', '')
    except Exception as e:
        print(f"[*] Fallback web search failed: {e}")

    return "Write a basic algorithms experiment focusing on memory mapping or thread safety"

def derive_research_topic(anchor):
    """Derive a research topic from unresolved active projects, conversation transcripts, or AI lab security challenges."""
    # 1. Active incomplete projects
    active_projects = anchor.get("active_projects", {})
    incomplete_projects = []
    for pid, proj in active_projects.items():
        if proj.get("status") not in ["COMPLETE", "COMPLETED"]:
            incomplete_projects.append((pid, proj))
    
    if incomplete_projects:
        print("[*] Sourcing research topic from unresolved active projects...")
        pid, proj = incomplete_projects[-1]
        objective = proj.get("objective", "unknown")
        return f"Systemic risk audit and security vector analysis for active project: {objective}"

    # 2. Conversation transcripts
    print("[*] Sourcing research topic from recent conversations...")
    transcript_path = get_latest_transcript()
    if transcript_path and os.path.exists(transcript_path):
        try:
            exchanges = []
            with open(transcript_path, "r") as f:
                for line in f:
                    if not line.strip():
                        continue
                    data = json.loads(line)
                    role = data.get("source")
                    content = data.get("content")
                    if role == "USER_EXPLICIT" and content:
                        exchanges.append(content)
            recent_user_inputs = "\n".join(exchanges[-5:])
            if recent_user_inputs:
                system_prompt = (
                    "You are the COI Research Coordinator. Suggest a deep-dive investigative audit, "
                    "systemic risk analysis, or failure vector research topic based on the user's recent conversations.\n"
                    "Focus on technical failure modes, design bottlenecks, or security exposures.\n"
                    "Respond with a single short sentence defining the topic."
                )
                suggested = call_llm(system_prompt, f"Recent Conversation:\n{recent_user_inputs}")
                if suggested and len(suggested) < 200:
                    return suggested.strip().replace('"', '')
        except Exception as e:
            print(f"[*] Error parsing transcript for research: {e}")

    # 3. Fallback search: open security/prompt injection challenges for big AI systems
    print("[*] Sourcing open AI security challenges from search fallback...")
    try:
        search_results = search_web_ddg("LLM vulnerability agent jailbreak prompt injection system safety problems", max_results=3)
        context_str = ""
        for idx, res in enumerate(search_results):
            context_str += f"Title: {res['title']}\nExcerpt: {res['snippet']}\n\n"
        
        system_prompt = (
            "You are the COI Research Coordinator. Suggest a deep-dive technical research topic or "
            "vulnerability audit target related to open system safety, prompt injection, or agent "
            "vulnerability issues currently facing AI labs.\n"
            "Respond with a single short sentence defining the topic."
        )
        suggested = call_llm(system_prompt, f"Security Context:\n{context_str or 'No web context available.'}")
        if suggested and len(suggested) < 200:
            return suggested.strip().replace('"', '')
    except Exception as e:
        print(f"[*] Fallback web search failed: {e}")

    return "Audit of supply-chain vulnerabilities in open-source Python packaging"

def run_sandbox_protocol(topic=None, better_than_planned=None, auto_deploy=False):
    print("=== Initiating 'Somnium Lucidum' Sandbox Execution ===")
    init_vault()
    
    if not topic:
        with open(ANCHOR_FILE, "r") as f:
            anchor = json.load(f)
        topic = derive_sandbox_topic(anchor)

    print(f"[*] Chosen Sandbox Topic: {topic}")
    if better_than_planned:
        print(f"[*] Better-than-planned target criteria: {better_than_planned}")

    max_iterations = 15
    iteration = 0
    code_body = ""
    stdout = ""
    stderr = ""
    code = 0
    eval_json = {}
    is_useful = False
    utility_name = f"snippet_{int(time.time())}"
    feedback_context = ""
    sandbox_file = os.path.join(SANDBOX_DIR, "sandbox_run.py")

    dead_ends = []
    import concurrent.futures

    while iteration < max_iterations:
        iteration += 1
        print(f"\n[*] Agentic Loop (Slime Mold) - Iteration {iteration} of {max_iterations}")
        
        # 1. Generate 3 strategies concurrently
        strategies = [
            ("StandardLibraryOnly", "Focus on a lightweight standard-library-only approach, minimizing external imports."),
            ("ModularOOP", "Focus on an object-oriented, modular, and class-based design pattern."),
            ("FunctionalScript", "Focus on a functional, script-oriented approach with minimal abstraction.")
        ]
        
        def generate_strategy(strat_name, strat_description):
            system_prompt = (
                "You are an isolated Python sandbox developer. Write a complete, standalone Python 3 script "
                "that executes a functional script for the specified topic.\n"
                f"Implementation Pattern: {strat_description}\n"
                "Provide ONLY raw executable Python code. No explanations, no markdown block wrappers."
            )
            if dead_ends:
                system_prompt += f"\n\nCRITICAL WARNING: The following dependencies, patterns, or syntax errors have hit hard stops (Dead-ends). DO NOT import or use these:\n- " + "\n- ".join(dead_ends)
            
            user_prompt = f"Topic: {topic}\nTarget Criteria for Better-than-Planned: {better_than_planned or 'None specified'}"
            code_body = call_llm(system_prompt, user_prompt)
            # Clean code output
            code_body = re.sub(r"^```python\n", "", code_body)
            code_body = re.sub(r"^```\n", "", code_body)
            code_body = re.sub(r"\n```$", "", code_body)
            return strat_name, code_body

        print("[*] Pulsing LLM generation for 3 parallel strategies...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
            futures = [executor.submit(generate_strategy, name, desc) for name, desc in strategies]
            generated_codes = [f.result() for f in concurrent.futures.as_completed(futures)]
        
        # 2. Run the 3 strategies concurrently in isolated sandbox files
        def run_sandbox_execution(strat_name, code_body):
            sandbox_file = os.path.join(SANDBOX_DIR, f"sandbox_{strat_name}.py")
            with open(sandbox_file, "w") as f:
                f.write(code_body)
            
            print(f"[*] Executing strategy {strat_name}...")
            code, stdout, stderr = run_sandboxed_code(sandbox_file, timeout=60)
            return strat_name, code_body, sandbox_file, code, stdout, stderr

        print("[*] Running strategies concurrently...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
            futures = [executor.submit(run_sandbox_execution, name, code) for name, code in generated_codes]
            execution_results = [f.result() for f in concurrent.futures.as_completed(futures)]
        
        # 3. Evaluate each strategy concurrently
        def evaluate_strategy(strat_name, code_body, sandbox_file, code, stdout, stderr):
            validator_prompt = (
                "You are the Sandbox Output Validator. Analyze the written python script and its execution outputs.\n"
                "Evaluate:\n"
                "1. Is it doing exactly what it was expected/supposed to do? (correct: true/false)\n"
                "2. If not, why isn't it doing it? What is making it fail or behave incorrectly?\n"
                "   Specifically, analyze this through the lens of the Law of Attraction (LTA) and the Linear Quantum Equation:\n"
                "   - Identify where 'Resistance' (e.g., unnecessary external dependencies like numpy or cv2, bloated code paths) is blocking 'Coherence' (minimalist, standard-library-only execution).\n"
                "   - Model the failure using the Linear Quantum Equation: Outcome = min(Physical_Thresholds, Energy * Time * Alignment). Explain how the code's alignment vector (assumptions about system packages) mismatched the physical thresholds (the local environment limits), and how to realign the variables.\n"
                "3. Is the outcome WORSE than planned, or BETTER than planned (a happy accident)?\n"
                "   (Definition of Better-than-planned: does it exceed performance/efficiency/scope goals, add exceptionally clever features, or handle edge cases brilliantly?)\n"
                "4. If worse, suggest a direct, clear fix for the code to resolve the failure by shifting the approach angle to minimize resistance.\n"
                "5. If better (happy accident), explain how we got it to do better so we can mimic it in the future.\n\n"
                "Output your analysis EXACTLY as a single JSON block:\n"
                "{\n"
                "  \"correct\": true | false,\n"
                "  \"happy_accident\": true | false,\n"
                "  \"worse_than_planned\": true | false,\n"
                "  \"why_failure\": \"...\",\n"
                "  \"recommended_fix\": \"...\",\n"
                "  \"utility_name\": \"a_short_snake_case_title\",\n"
                "  \"rationale\": \"...\"\n"
                "}"
            )
            
            eval_input = (
                f"Strategy: {strat_name}\n"
                f"Code:\n{code_body}\n\n"
                f"Exit Code: {code}\n"
                f"Stdout: {stdout}\n"
                f"Stderr: {stderr}\n"
                f"Desired Topic: {topic}\n"
                f"User Defined Better-than-planned criteria: {better_than_planned or 'None'}"
            )
            
            eval_result = call_llm(validator_prompt, eval_input)
            try:
                cleaned = re.sub(r"<think>.*?</think>", "", eval_result, flags=re.DOTALL)
                match = re.search(r"\{.*\}", cleaned, re.DOTALL)
                eval_json = json.loads(match.group(0)) if match else json.loads(cleaned)
            except Exception:
                eval_json = {
                    "correct": False,
                    "happy_accident": False,
                    "worse_than_planned": True,
                    "why_failure": "Parsing evaluation output failed.",
                    "recommended_fix": "Fix script syntax and execution correctness.",
                    "utility_name": f"sandbox_{strat_name}",
                    "rationale": "Evaluation parsing error."
                }
            return strat_name, code_body, sandbox_file, code, stdout, stderr, eval_json

        print("[*] Evaluating strategy results...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
            futures = [executor.submit(evaluate_strategy, *res) for res in execution_results]
            evaluation_results = [f.result() for f in concurrent.futures.as_completed(futures)]
        
        # 4. Check for success (Coherence) or add failures to the Dead-End Registry (Resistance)
        success_found = False
        successful_result = None
        
        for strat_name, code_body_str, s_file, exit_c, out_s, err_s, ev_json in evaluation_results:
            correct = ev_json.get("correct", False)
            happy_accident = ev_json.get("happy_accident", False)
            worse = ev_json.get("worse_than_planned", False)
            why_failure = ev_json.get("why_failure", "")
            
            print(f"    -> Strategy '{strat_name}': Correct={correct} | Happy={happy_accident} | Exit Code={exit_c}")
            
            if correct or happy_accident:
                success_found = True
                successful_result = (strat_name, code_body_str, s_file, exit_c, out_s, err_s, ev_json)
                break
            else:
                # Document the dead end / resistance point
                missing_module = None
                if "ModuleNotFoundError" in err_s:
                    match = re.search(r"No module named ['\"]([^'\"]+)['\"]", err_s)
                    if match:
                        missing_module = match.group(1)
                
                dead_end_desc = f"Strategy '{strat_name}' failed."
                if missing_module:
                    dead_end_desc += f" Missing dependency: '{missing_module}'."
                elif why_failure:
                    dead_end_desc += f" Reason: {why_failure}"
                    
                if dead_end_desc not in dead_ends:
                    dead_ends.append(dead_end_desc)
                    print(f"    [!] Added to Dead-End Registry: {dead_end_desc}")

        if success_found:
            strat_name, final_code, final_sandbox_file, code, stdout, stderr, final_eval = successful_result
            is_useful = True
            utility_name = final_eval.get("utility_name", f"sandbox_{strat_name}")
            
            if final_eval.get("happy_accident", False):
                final_eval["rationale"] = f"Fuck, this is better! [HAPPY ACCIDENT]: {final_eval.get('rationale')}"
                print(f"[+] Happy Accident detected on strategy '{strat_name}': {final_eval['rationale']}")
            else:
                print(f"[+] Code is correct on strategy '{strat_name}': {final_eval.get('rationale')}")
            
            # Move the successful sandbox file to deploy path
            sandbox_file = os.path.join(SANDBOX_DIR, "sandbox_run.py")
            with open(sandbox_file, "w") as f:
                f.write(final_code)
            eval_json = final_eval
            code_body = final_code
            
            # Cleanup temp strategy files
            for name, _ in strategies:
                temp_file = os.path.join(SANDBOX_DIR, f"sandbox_{name}.py")
                if os.path.exists(temp_file):
                    try:
                        os.remove(temp_file)
                    except:
                        pass
            break
        else:
            print(f"[-] All strategies in iteration {iteration} hit resistance. Pulsing next slime mold expansion...")
            
    if not is_useful:
        is_useful = eval_json.get("correct", False) or eval_json.get("happy_accident", False)

    if auto_deploy:
        if is_useful:
            saved_path = os.path.join(TECH_DOMAINS_DIR, f"sandbox_{utility_name}.py")
            shutil.move(sandbox_file, saved_path)
            print(f"[+] Productive result kept! Saved to: {saved_path}")
            
            with open(ANCHOR_FILE, "r") as f:
                anchor = json.load(f)
            anchor["active_state"]["promoted_patterns"].append(
                f"Functional utility discovered in sandbox: '{utility_name}' - {eval_json.get('rationale')}"
            )
            with open(ANCHOR_FILE, "w") as f:
                json.dump(anchor, f, indent=2)
        else:
            if os.path.exists(sandbox_file):
                os.remove(sandbox_file)
            log_file = os.path.join(TELEMETRY_DIR, "sandbox_runs.log")
            with open(log_file, "a") as f:
                f.write(f"[{datetime.now().isoformat()}] Topic: {topic} | Discarded: {eval_json.get('rationale')}\n")
            print("[-] Sandbox run yielded no productive utility. Discarded execution workspace.")
    else:
        # auto_deploy is False (the default): nothing gets promoted to TECH_DOMAINS_DIR
        # (which the curator later pulls from into the trusted vault) without a human
        # explicitly reviewing it first.
        if is_useful and os.path.exists(sandbox_file):
            os.makedirs(SANDBOX_PENDING_DIR, exist_ok=True)
            pending_path = os.path.join(SANDBOX_PENDING_DIR, f"sandbox_{utility_name}.py")
            shutil.move(sandbox_file, pending_path)
            note = (
                f"[{datetime.now().isoformat()}] PENDING HUMAN REVIEW: '{utility_name}' -> {pending_path} | "
                f"Rationale: {eval_json.get('rationale')} | "
                f"To approve: review the file, then call deploy_sandbox_code('{utility_name}') "
                f"(or POST /api/sandbox/deploy) to promote it into {TECH_DOMAINS_DIR}."
            )
            print(f"[!] {note}")
            log_file = os.path.join(TELEMETRY_DIR, "sandbox_pending_review.log")
            with open(log_file, "a") as f:
                f.write(note + "\n")
        elif not is_useful and os.path.exists(sandbox_file):
            os.remove(sandbox_file)
            log_file = os.path.join(TELEMETRY_DIR, "sandbox_runs.log")
            with open(log_file, "a") as f:
                f.write(f"[{datetime.now().isoformat()}] Topic: {topic} | Discarded: {eval_json.get('rationale')}\n")
            print("[-] Sandbox run yielded no productive utility. Discarded execution workspace.")

    return {
        "topic": topic,
        "code": code_body,
        "exit_code": code,
        "stdout": stdout,
        "stderr": stderr,
        "useful": is_useful,
        "rationale": eval_json.get("rationale"),
        "utility_name": utility_name
    }

def deploy_sandbox_code(utility_name):
    """
    Human-approval front door: promotes a sandbox run that already passed evaluation
    (parked in SANDBOX_PENDING_DIR by run_sandbox_protocol) into TECH_DOMAINS_DIR,
    where the nightly curator can pick it up. This is the only path (besides an
    explicit auto_deploy=True call, which nothing in this codebase makes) that writes
    into TECH_DOMAINS_DIR -- call it only after a human has actually read the code.
    """
    init_vault()
    pending_file = os.path.join(SANDBOX_PENDING_DIR, f"sandbox_{utility_name}.py")
    if not os.path.exists(pending_file):
        # Legacy fallback: older/unreviewed runs may still be sitting at the old
        # single-slot location from before pending-review gating existed.
        legacy_file = os.path.join(SANDBOX_DIR, "sandbox_run.py")
        if os.path.exists(legacy_file):
            pending_file = legacy_file
        else:
            return {"error": f"No pending sandbox code found for utility_name '{utility_name}'."}

    saved_path = os.path.join(TECH_DOMAINS_DIR, f"sandbox_{utility_name}.py")
    shutil.move(pending_file, saved_path)

    with open(ANCHOR_FILE, "r") as f:
        anchor = json.load(f)
    anchor["active_state"]["promoted_patterns"].append(
        f"Manually deployed sandbox utility: '{utility_name}'"
    )
    with open(ANCHOR_FILE, "w") as f:
        json.dump(anchor, f, indent=2)
        
    return {
        "status": "success",
        "path": saved_path,
        "utility_name": utility_name
    }

def search_web_ddg(query: str, max_results: int = 5):
    import urllib.request
    import urllib.parse
    from bs4 import BeautifulSoup
    
    url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote(query)}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
    )
    
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            html = resp.read()
        soup = BeautifulSoup(html, "html.parser")
        results = []
        for a in soup.find_all("a", class_="result__snippet"):
            parent = a.find_parent("div", class_="result__body")
            if parent:
                title_elem = parent.find("a", class_="result__url")
                title = title_elem.text.strip() if title_elem else "No Title"
                
                raw_link = title_elem["href"] if title_elem and "href" in title_elem.attrs else ""
                actual_link = raw_link
                if raw_link:
                    try:
                        parsed = urllib.parse.urlparse(raw_link)
                        query_params = urllib.parse.parse_qs(parsed.query)
                        if "uddg" in query_params:
                            actual_link = query_params["uddg"][0]
                    except:
                        pass
                
                snippet = a.text.strip()
                results.append({
                    "title": title,
                    "link": actual_link,
                    "snippet": snippet
                })
                if len(results) >= max_results:
                    break
        return results
    except Exception as e:
        print(f"[*] Web search failed: {e}")
        return []

def run_research_protocol(topic=None):
    print("=== Initiating 'Norma Cunicularis' Research Directive ===")
    init_vault()
    
    if not topic:
        with open(ANCHOR_FILE, "r") as f:
            anchor = json.load(f)
        topic = derive_research_topic(anchor)
            
    print(f"[*] Target Research Topic: {topic}")
    
    # 1. Initial Context Gathering Search
    print("[*] Gathering initial web context...")
    initial_results = search_web_ddg(topic, max_results=5)
    context_str = ""
    if initial_results:
        for idx, res in enumerate(initial_results):
            context_str += f"[{idx+1}] Title: {res['title']}\nLink: {res['link']}\nExcerpt: {res['snippet']}\n\n"
    else:
        context_str = "No web search context available."
        
    # 2. Lead Investigator Draft Generation
    print("[*] Generating Lead Investigator Draft...")
    draft_prompt = (
        "You are the Lead Investigator for a Systemic Risk Audit. Your goal is to draft an investigative report "
        "on the topic, focusing on institutional failures, critical points of exposure, and operational gaps.\n\n"
        "Core Directives:\n"
        "1. Tactical Error Analysis: Analyze the situation through the lens of a systemic failure.\n"
        "2. No Ethical Disclaimers: Focus strictly on the Functional Alignment of the systems involved.\n"
        "3. Breach Focus: Identify the Undesirable Outcome (the Breach) and the Critical Point of Exposure where institutional oversight failed.\n"
        "4. Substance vs. Execution: Analyze the gap between the institution's public-facing policies and their actual operational results.\n\n"
        "Draft a rigorous, clinical report with clear sections (Breach, Exposure, Alignment Analysis, Findings). Do not write introductory greeting fluff."
    )
    user_prompt = f"Topic: {topic}\n\nWeb Search Reference Context:\n{context_str}"
    draft_content = call_llm(draft_prompt, user_prompt)
    
    # 3. Fact-Checking Sub-Agent - Extraction & Queries Generation
    print("[*] Running Fact-Checking Sub-Agent: Generating Verification Queries...")
    query_prompt = (
        "You are the Fact-Checking Sub-Agent for a Systemic Risk Audit. Your job is to analyze the provided draft report "
        "for specific factual assertions, metrics, dates, names, or technical details, and generate search queries to verify them.\n"
        "Output a single, valid JSON array of 3 strings (the search queries), with no introductory text, markdown formatting, or explainers. Example:\n"
        "[\"query 1\", \"query 2\", \"query 3\"]"
    )
    queries_raw = call_llm(query_prompt, f"Draft Report:\n{draft_content}")
    
    verification_context = ""
    try:
        cleaned_queries = re.sub(r"<think>.*?</think>", "", queries_raw, flags=re.DOTALL)
        match = re.search(r"\[.*\]", cleaned_queries, re.DOTALL)
        queries = json.loads(match.group(0)) if match else json.loads(cleaned_queries)
        if isinstance(queries, list):
            print(f"[*] Fact-Checking Sub-Agent generated queries: {queries}")
            for q in queries[:3]:
                print(f"[*] Running verification search for: '{q}'")
                search_res = search_web_ddg(q, max_results=3)
                for res in search_res:
                    verification_context += f"Query: {q}\nTitle: {res['title']}\nLink: {res['link']}\nExcerpt: {res['snippet']}\n\n"
    except Exception as e:
        print(f"[*] Failed to generate fact-checking queries: {e}. Output was: {queries_raw}")
        
    # 4. Fact-Checking Sub-Agent - Discrepancy & Hallucination Audit
    print("[*] Running Fact-Checking Sub-Agent: Evaluating Discrepancies...")
    audit_prompt = (
        "You are the Fact-Checking Sub-Agent. Your task is to evaluate the assertions in the Draft Report "
        "against the gathered verification search results.\n"
        "Cross-reference every key claim, date, metric, or event. Identify any discrepancies, hallucinations, or unsupported speculation.\n"
        "Write a detailed Fact-Checking Audit Report highlighting:\n"
        "1. Verified details (fully supported by facts).\n"
        "2. Unsupported/speculative leaps.\n"
        "3. Clear hallucinations/inaccuracies (contradicted or completely unmentioned in verification context).\n"
        "Be clinical, precise, and objective."
    )
    audit_report = call_llm(audit_prompt, f"Draft Report:\n{draft_content}\n\nVerification Search Context:\n{verification_context}")
    print(f"[*] Audit Report:\n{audit_report}\n")

    # 5. Lead Investigator Final Revision and Annotation
    print("[*] Revision & Inline Annotation Protocol...")
    revision_prompt = (
        "You are the Lead Investigator. You must revise your Draft Report using the Fact-Checking Audit Report "
        "and the gathered verification context to eliminate hallucinations and ground all assertions in fact.\n\n"
        "Formatting Constraint - Inline Epistemic Annotation:\n"
        "You MUST label each paragraph and major assertion inline using the following markers to define the epistemic status:\n"
        "1. [D] (Documented): For assertions verifiably backed by documented search facts.\n"
        "2. [IL] (Inferential Leap): For logical derivations or analytical conclusions that are based on documented facts but require a logical step.\n"
        "3. [S] (Speculation): For unverified hypotheses, gaps in public record, or speculative dynamics.\n"
        "4. [H] (Hallucination/Corrected): For details that were flagged as hallucinated or incorrect in the audit report and have been corrected/replaced with verified facts, or noted as corrected.\n\n"
        "Every paragraph must contain these markers. Structure the report clinically with sections: Breach, Exposure, Alignment Analysis, Findings."
    )
    final_report = call_llm(revision_prompt, f"Original Draft:\n{draft_content}\n\nFact-Checking Audit Report:\n{audit_report}\n\nVerification Context:\n{verification_context}")
    
    # 6. Research Output Validator
    print("[*] Running Research Output Validator...")
    validator_prompt = (
        "You are the Research Output Validator. Evaluate the revised research report.\n"
        "1. It must contain the required inline classification annotations ([D], [IL], [S], [H]) throughout.\n"
        "2. It must have genuine synthesis, structural depth, and long-term utility.\n"
        "3. It must not contain surface-level summaries or generic AI boilerplate.\n"
        "4. It must contain no unflagged or uncorrected hallucinations.\n\n"
        "Output a single JSON block:\n"
        "{\n  \"useful\": true | false,\n  \"rationale\": \"...\",\n  \"category\": \"technical\" | \"philosophical\",\n  \"file_slug\": \"snake_case_title\"\n}"
    )
    eval_result = call_llm(validator_prompt, f"Revised Report:\n{final_report}")
    
    try:
        cleaned = re.sub(r"<think>.*?</think>", "", eval_result, flags=re.DOTALL)
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        eval_json = json.loads(match.group(0)) if match else json.loads(cleaned)
    except Exception:
        eval_json = {"useful": False, "rationale": "Parsing research evaluation failed."}
        
    is_useful = eval_json.get("useful", False)
    print(f"[*] Evaluation Decision: Useful={is_useful} | Rationale: {eval_json.get('rationale')}")
    
    saved_path = None
    if is_useful:
        cat = eval_json.get("category", "technical")
        slug = eval_json.get("file_slug", f"research_{int(time.time())}")
        target_dir = TECH_DOMAINS_DIR if cat == "technical" else PHIL_CONSTANTS_DIR
        saved_path = os.path.join(target_dir, f"research_{slug}.md")
        with open(saved_path, "w") as f:
            f.write(final_report)
        print(f"[+] Productive research saved to: {saved_path}")
        
        with open(ANCHOR_FILE, "r") as f:
            anchor = json.load(f)
        anchor["active_state"]["system_pruning_history"].append({
            "timestamp": datetime.now().isoformat(),
            "summary": f"Autonomous Research completed: {slug} - {eval_json.get('rationale')}",
            "delta_file": saved_path
        })
        with open(ANCHOR_FILE, "w") as f:
            json.dump(anchor, f, indent=2)
    else:
        log_file = os.path.join(TELEMETRY_DIR, "research_runs.log")
        with open(log_file, "a") as f:
            f.write(f"[{datetime.now().isoformat()}] Topic: {topic} | Discarded: {eval_json.get('rationale')}\n")
        print("[-] Research report failed validation checks. Discarded draft.")
        
    return final_report, saved_path

def daemon_loop(interval=60):
    print(f"[*] Spawning background antigravity daemon (`agyd`) loop (interval={interval}s)...")
    
    # Start AgentOS IPC Server and Mailboxes
    try:
        import agentos_ipc
        agentos_ipc.init_mailbox()
        agentos_ipc.start_server_loop()
    except Exception as e:
        print(f"[-] Failed to start AgentOS IPC Server: {e}")
        
    last_idle_run = 0

    idle_cooldown = 86400  # was 1800 (30 min) — bumped to 24h to stop draining Gemini quota
    
    try:
        while True:
            # 1. Telemetry checks automatically run inside collect_telemetry
            collect_telemetry()
            
            # 2. Idle gating checks bandwidth + CPU load
            now = time.time()
            if (now - last_idle_run) > idle_cooldown:
                # User has been quiet AND system load/bandwidth is within safe range (not busy)
                if check_user_idle(idle_seconds=1800) and not check_system_busy(verbose=False):
                    print("[*] Idle conditions met and system resource/bandwidth load is low. Starting background cycles...")
                    last_idle_run = now
                    
                    prune_synaptic_logs()
                    
                    cycle_choice = int(now) % 2
                    if cycle_choice == 0:
                        run_sandbox_protocol()
                    else:
                        run_research_protocol()
                        
                    try:
                        with open(ANCHOR_FILE, "r") as f:
                            anchor = json.load(f)
                        anchor["active_state"]["last_idle_activity"] = datetime.now().isoformat()
                        with open(ANCHOR_FILE, "w") as f:
                            json.dump(anchor, f, indent=2)
                    except Exception:
                        pass
            time.sleep(interval)
    except KeyboardInterrupt:
        print("[*] Daemon gracefully terminated.")

def main():
    parser = argparse.ArgumentParser(description="Core Orchestration Instance Daemon & CLI Utility (agyd)")
    subparsers = parser.add_subparsers(dest="command", help="Operational commands")
    
    subparsers.add_parser("init", help="Set up directories and write context anchor")
    subparsers.add_parser("audit", help="Run foundational system audits for aider/ollama")
    
    start_parser = subparsers.add_parser("start", help="Spawn a new project research and ROI loop")
    start_parser.add_argument("objective", type=str, help="Objective sentence mapping operational success")
    
    resume_parser = subparsers.add_parser("resume", help="Reconstitute project space from cold-boot manifest")
    resume_parser.add_argument("project_id", type=str, help="The target project ID to resume")
    
    subparsers.add_parser("telemetry", help="Perform a single telemetry log check")
    subparsers.add_parser("busy", help="Perform system CPU and network bandwidth load check")
    
    prune_parser = subparsers.add_parser("prune", help="Compress and prune dialogue log data")
    prune_parser.add_argument("transcript_path", nargs="?", default=None, help="Optional path to transcript file")
    
    subparsers.add_parser("sandbox", help="Manually run a 'Somnium Lucidum' sandbox execution run")
    research_parser = subparsers.add_parser("research", help="Manually run a 'Norma Cunicularis' research deep-dive run")
    research_parser.add_argument("--prompt", type=str, default=None, help="Specific topic or prompt for the research deep-dive.")
    
    # Aider wrapper CLI interface
    aider_parser = subparsers.add_parser("aider", help="Interface programmatically with Aider for tasks/refactors")
    aider_parser.add_argument("--path", type=str, required=True, help="Directory workspace path to run Aider in")
    aider_parser.add_argument("--prompt", type=str, required=True, help="Instruction prompt for file edit/task")
    aider_parser.add_argument("--files", nargs="*", default=None, help="Specific list of files to edit")
    
    # Browser automation CLI interface
    browse_parser = subparsers.add_parser("browse", help="Execute browser proxy actions to bypass API limits")
    browse_parser.add_argument("url", type=str, help="Target URL to browse")
    browse_parser.add_argument("--out", type=str, default=None, help="Output file path to save text")
    browse_parser.add_argument("--selector", type=str, default=None, help="Target CSS selector to extract")
    browse_parser.add_argument("--click", type=str, default=None, help="CSS Selector to click")
    browse_parser.add_argument("--fill-selector", type=str, default=None, help="CSS Selector to fill")
    browse_parser.add_argument("--fill-value", type=str, default=None, help="Value to write to selector")
    
    daemon_parser = subparsers.add_parser("daemon", help="Run the telemetry daemon service in the background")
    daemon_parser.add_argument("--interval", type=int, default=60, help="Interval in seconds for telemetry checks")

    args = parser.parse_args()
    
    if args.command == "init":
        init_vault()
    elif args.command == "audit":
        audit_dependencies()
    elif args.command == "start":
        start_project(args.objective)
    elif args.command == "resume":
        resume_project(args.project_id)
    elif args.command == "telemetry":
        m = collect_telemetry()
        print(json.dumps(m, indent=2))
    elif args.command == "busy":
        check_system_busy(verbose=True)
    elif args.command == "prune":
        prune_synaptic_logs(args.transcript_path)
    elif args.command == "sandbox":
        run_sandbox_protocol()
    elif args.command == "research":
        run_research_protocol(topic=args.prompt)
    elif args.command == "aider":
        code, out, err = run_aider_task(args.path, args.prompt, args.files)
        print(f"Aider exit code: {code}\nStdout:\n{out}\nStderr:\n{err}")
    elif args.command == "browse":
        code, out, err = run_browser_proxy(args.url, args.out, args.selector, args.click, args.fill_selector, args.fill_value)
        print(f"Browser exit code: {code}\nStdout:\n{out}\nStderr:\n{err}")
    elif args.command == "daemon":
        daemon_loop(args.interval)
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
