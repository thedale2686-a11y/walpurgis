# AgentOS: Sovereign AI Operating System Control Plane

An autonomous, stateful, and secure **agentic operating system** that runs directly on top of Linux. It is designed to run locally on consumer-grade hardware (sub-$1000 Mini PCs) with a seamless remote link (via Tailscale) to your mobile devices.

### 🌐 The Control Interfaces
AgentOS spins up a local web host interface (`http://localhost:8080`) providing a premium, dynamic console to chat, run builds, inspect file histories, and monitor background agent tasks.

### 🧠 Model-Agnostic Hybrid Execution
You can run AgentOS:
1. **Fully Locally:** Utilizing local CPU-only model runtimes (via Ollama running `qwen2.5-coder`, `llama3.1`, etc.).
2. **Via Cloud/Frontier APIs:** Seamlessly route task execution to high-speed cloud APIs like Google Gemini (via the `agy` CLI daemon) or Anthropic Claude (using `/claude` to pass instructions directly to Claude Code on your host) when you want maximum speed and reasoning depth without sacrificing local system control.

---

## 🛠️ ARCHITECTURAL STACK

AgentOS shifts from stateless, linear AI assistance to a persistent, stateful, and resource-bounded supervisor-agent execution container.

```
                         [ USER / PHONE INTERFACE ]
                                    │
                       (Tailscale VPN Secure Tunnel)
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 1. THE CHAT ROUTER (web_server.py Gateway)                              │
│    Is it a system/build command?                                        │
│    ├─ YES ──> Route to stateful agy CLI agent loop (Autonomous Mode)    │
│    └─ NO  ──> Route to direct LLM call_llm (Conversational Mode)        │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ├──────────────────────────┐
                                    ▼ (Conversational)         ▼ (Autonomous Build)
┌──────────────────────────────────────────────┐     ┌─────────────────────┐
│ 2. DENSE MEMORY COMPILER (general_chat_hist) │     │ 3. COI ORCHESTRATOR │
│    Metadata lookup: Reads token-light JSON   │     │    (agyd.py daemon) │
│    Index in brain vault (~88% token savings).│     └─────────────────────┘
└──────────────────────────────────────────────┘                │
                                    │                           ▼
                                    │                ┌─────────────────────┐
                                    │                │ 4. THE SANDBOX JAIL │
                                    │                │    (bubblewrap v3)  │
                                    │                └─────────────────────┘
                                    │                           │
                                    └───────────┬───────────────┘
                                                ▼
                                   [ HYDRATOR / DECOMPILER ]
                                                │
                                                ▼
                                    [ NATURAL HUMAN OUT ]
```

---

## ⚡ 1. CHAT ROUTING GATEWAY (web_server.py)

To solve multi-second latency and high token consumption for standard conversation:
* **Conversational Pass (Mode 1 - Brainstorming):** Routes standard questions or greetings directly to the LLM backend via `call_llm` using a persistent local memory file (`general_chat_history.json`). Response latency is dropped from **23+ seconds to under 1.5 seconds**.
* **Build Pass (Mode 2 - Active Alignment):** Detects code generation or file writing intent and routes it through the stateful `agy` CLI to execute the full validation and editing loop.
* **Slash Commands:** Integrated `/claude <instructions>` bridge to execute Anthropic prompts in non-interactive print mode (`claude -p`) on host.

---

## 📦 2. SANDBOX MEMORY TREE COMPRESSION

Designed to stop wasting tokens on human-readable markdown files when read by AI agents:
* **Compilation:** Compiles verbose markdown logs into a Dense Symbolic Packet (DSP) containing metadata and semantic claims, compressing the body text with gzip/base64.
* **Fidelity:** Verified at **100% character-for-character reconstruction** (completely lossless).
* **Efficiency:** Achieved **88.05% token savings** during search/index retrieval scans (only parsing the metadata/claims header).
* **Heuristics:** Configured to skip compiling files under 1.5 KB where formatting overhead exceeds text savings.

---

## 🛡️ 3. THE "IRON WALL V3" EXECUTION SANDBOX

To prevent untrusted, LLM-generated code from starving the host machine or executing destructive actions, the runtime is hardened using Linux kernel-level enforcement:
1. **Fork-Scoped Limits:** Process-wide resource limits (`ulimit -v 2097152` for 2GB virtual memory, `ulimit -f 51200` for 50MB file size caps) are applied strictly post-fork to avoid polluting the parent supervisor daemon.
2. **Namespace Hardening:** Jails processes using Bubblewrap (`bwrap --unshare-all --unshare-net`) to completely isolate network traffic, PIDs, mounts, and IPC. Drops all capabilities (`--cap-drop ALL`).
3. **Filesystem Confinement:** Mounts an empty root and binds only necessary system paths (`/usr`, `/lib`, `/bin`, `/lib64`). The home directory `/home/<user>` (and `.env` secrets) is completely inaccessible.
4. **AppArmor Exception:** Ubuntu 24.04 unprivileged user namespace restrictions are bypassed specifically for the `bwrap` executable via `/etc/apparmor.d/usr.bin.bwrap`, preserving unprivileged sandboxing.
5. **Hardware Isolation:** Execution is pinned to exclude CPU Core 0 and Core 8 (verified thread siblings sharing execution units) to ensure a physical core pair is reserved for the supervisor.
6. **OOM Protection:** Sandbox child's OOM score is set to `1000` (preferred target to kill), while the supervisor systemd unit is set to `OOMScoreAdjust=-1000`.

---

## 🚀 HOST SETUP & INSTALLATION

To deploy this control plane on a new Linux host, run the simplified bootstrap installer:

```bash
git clone https://github.com/<your-username>/AgentOS.git
cd AgentOS
chmod +x install.sh
./install.sh
```

### What the installer does:
1. Installs system package dependencies (`bubblewrap`, `tailscale`, `python3-pip`).
2. Configures the AppArmor profile exception for Bubblewrap (`usr.bin.bwrap`) to allow unprivileged user namespaces.
3. Deploys systemd user services to `~/.config/systemd/user/` and starts the `agyd` and `agy-web` services automatically.
4. Initializes a secrets template file at `~/.agy/core/.env` for your API keys.

---

## 🧭 IMPLEMENTATION ROADMAP

The following gaps are mapped for the final release:
1. **Chat/Build Sandboxing:** Wrap the `/api/chat` build calls and `/claude` command execution inside the new Bubblewrap sandbox.
2. **Code Comment Housekeeping:** Update the stale AppArmor warning comments in `agyd.py:121-135` since the unprivileged userns exception is now fully deployed and functional.
3. **Seccomp Filters:** Add a seccomp filter to block dangerous unprivileged syscalls (`ptrace`, `unshare`, etc.) inside the jail.
4. **Cgroups Enforcement:** Migrate CPU affinity and memory caps from ulimit/taskset to a cgroups v2 controller for hard OS-level partitioning.

---

## ⚠️ CAVEATS & LIMITATIONS

* **Hardcoded Home Directory Conventions:** Several core backend modules (`web_server.py`, `agyd.py`, and `weed_tracker.py`) currently assume `/home/dale` as the home directory location for localized configuration settings and custom local dependencies (like `google_helper.py`).
  - **Workaround for external hosts:** If you deploy this repository on a different username/directory layout, you must perform a global search-and-replace to map `/home/dale/` to your target user's `$HOME` path, or create a local compatibility symlink: `sudo ln -s /home/$USER /home/dale`.

