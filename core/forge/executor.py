# Executes approved proposals: apt/pip/npm installs, or the sandboxed LLM build loop.
import os
import sys
import re
import subprocess
import tempfile

from . import config, store

sys.path.insert(0, "/home/dale/.agy/core")
from agyd import call_llm, run_sandboxed_code  # noqa: E402

ADDR_RE = re.compile(r"0x[0-9a-fA-F]+|line \d+|:\d+:")
BUILD_SYSTEM_PROMPT = (
    "Write a complete standalone Python 3 script, stdlib-only preferred, that fulfils this capability spec. "
    "The script must, when run with no arguments, perform a self-demonstration on sample data and print "
    "evidence it works. Provide ONLY raw executable Python code."
)


def _run(cmd, timeout):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout.strip(), r.stderr.strip()
    except subprocess.TimeoutExpired:
        return -9, "", f"timed out after {timeout}s"
    except Exception as e:
        return -1, "", str(e)


def _valid_pkg_arg(cmd):
    # defense in depth: last argv token of an install command must be a validated package name
    return bool(cmd) and bool(config.PKG_NAME_RE.match(cmd[-1]))


def execute(req):
    req["status"] = "executing"
    store.add_history(req, "executing", req["proposal"]["action"])
    store.save(req)
    action = req["proposal"]["action"]
    dispatch = {
        "already_installed": _already_installed,
        "install_apt": _install_apt,
        "install_pip": _install_pip,
        "install_npm": _install_npm,
        "build_python": _build_python,
    }
    fn = dispatch.get(action)
    try:
        result = fn(req) if fn else {"ok": False, "report": f"unknown action '{action}'", "artifacts": []}
    except Exception as e:
        result = {"ok": False, "report": f"executor error: {e}", "artifacts": []}
    req["result"] = result
    req["status"] = "done" if result.get("ok") else "failed"
    store.add_history(req, req["status"], result.get("report", "")[:200])
    store.save(req)
    return req


def _already_installed(req):
    return {"ok": True, "report": "Already installed; nothing to do.", "artifacts": []}


def _install_apt(req):
    cmd = req["proposal"]["command"]
    if not _valid_pkg_arg(cmd):
        return {"ok": False, "report": "refused: invalid package name", "artifacts": []}
    rc, _, _ = _run(["sudo", "-n", "true"], 10)
    if rc != 0:
        pkg = cmd[-1]
        store.add_history(req, "apt_check", "sudo requires password")
        return {"ok": False, "report": f"sudo requires password; run manually: sudo apt-get install -y {pkg}", "artifacts": []}
    rc, out, err = _run(cmd, 300)
    store.add_history(req, "apt_install", f"rc={rc}")
    if rc == 0:
        return {"ok": True, "report": f"Installed via apt. {out[-400:]}", "artifacts": []}
    return {"ok": False, "report": f"apt-get failed (rc={rc}): {err[-400:]}", "artifacts": []}


def _ensure_venv():
    if not os.path.exists(config.FORGE_VENV_PY):
        os.makedirs(config.DATA_DIR, exist_ok=True)
        subprocess.run(["python3", "-m", "venv", config.FORGE_VENV_DIR], capture_output=True, timeout=120)


def _install_pip(req):
    cmd = req["proposal"]["command"]
    if not _valid_pkg_arg(cmd):
        return {"ok": False, "report": "refused: invalid package name", "artifacts": []}
    name = cmd[-1]
    _ensure_venv()
    cmd = [config.FORGE_VENV_PIP, "install", name]
    rc, out, err = _run(cmd, 300)
    store.add_history(req, "pip_install", f"rc={rc}")
    if rc != 0:
        return {"ok": False, "report": f"pip install failed (rc={rc}): {err[-400:]}", "artifacts": []}
    bin_dir = os.path.join(config.FORGE_VENV_DIR, "bin")
    report = f"Installed '{name}' into {config.FORGE_VENV_DIR}. Binaries/modules under {bin_dir}."
    candidate = os.path.join(bin_dir, name)
    if os.path.exists(candidate):
        local_bin = os.path.expanduser("~/.local/bin")
        os.makedirs(local_bin, exist_ok=True)
        link = os.path.join(local_bin, name)
        if not os.path.exists(link):
            os.symlink(candidate, link)
            report += f" Symlinked to {link}."
    return {"ok": True, "report": report, "artifacts": []}


def _install_npm(req):
    cmd = req["proposal"]["command"]
    if not _valid_pkg_arg(cmd):
        return {"ok": False, "report": "refused: invalid package name", "artifacts": []}
    rc, out, err = _run(cmd, 300)
    store.add_history(req, "npm_install", f"rc={rc}")
    if rc == 0:
        return {"ok": True, "report": f"Installed via npm. {out[-400:]}", "artifacts": []}
    return {"ok": False, "report": f"npm install failed (rc={rc}): {err[-400:]}", "artifacts": []}


def _error_signature(stderr):
    lines = [l for l in (stderr or "").splitlines() if l.strip()]
    if not lines:
        return ""
    return ADDR_RE.sub("", lines[-1]).strip()


def _slug(summary):
    s = re.sub(r"[^a-z0-9]+", "_", (summary or "").lower()).strip("_")
    return (s or "custom_tool")[:40]


def _strip_fences(code):
    code = re.sub(r"^```(?:python)?\n", "", code.strip())
    code = re.sub(r"\n```$", "", code)
    return code


def _build_python(req):
    build_spec = req["proposal"]["build_spec"]
    last_err = None
    last_sig = None
    for i in range(1, 4):
        user_prompt = build_spec
        if last_err:
            user_prompt += f"\n\nPrevious attempt failed with this error, fix it:\n{last_err}"
        store.add_history(req, "generate_attempt", f"iteration {i}")
        code = call_llm(BUILD_SYSTEM_PROMPT, user_prompt)
        code = re.sub(r"<think>.*?</think>", "", code, flags=re.DOTALL)
        code = _strip_fences(code)
        os.makedirs(config.DATA_DIR, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(suffix=".py", dir=config.DATA_DIR)
        with os.fdopen(fd, "w") as f:
            f.write(code)
        rc, out, err = run_sandboxed_code(tmp_path, timeout=60)
        store.add_history(req, "sandbox_run", f"iteration {i} rc={rc}")
        if rc == 0:
            summary = req["intent"].get("summary") or "custom_tool"
            slug = _slug(summary)
            build_dir = os.path.join(config.BUILT_DIR, slug)
            os.makedirs(build_dir, exist_ok=True)
            script_path = os.path.join(build_dir, f"{slug}.py")
            with open(script_path, "w") as f:
                f.write(code)
            usage_path = os.path.join(build_dir, "USAGE.md")
            with open(usage_path, "w") as f:
                f.write(
                    f"{summary}\n"
                    f"Run: python3 {script_path}\n"
                    "Validated in a sandboxed run; no network guarantees outside the sandbox.\n"
                )
            os.remove(tmp_path)
            return {"ok": True, "report": f"Build succeeded on attempt {i}. Validation stdout: {out[:400]}",
                    "artifacts": [script_path, usage_path]}
        os.remove(tmp_path)
        sig = _error_signature(err)
        if sig and sig == last_sig:
            return {"ok": False, "report": f"circuit breaker: repeated identical error: {sig}", "artifacts": []}
        last_sig = sig
        last_err = err
    return {"ok": False, "report": f"build failed after 3 attempts. last error: {(last_err or 'unknown')[-400:]}", "artifacts": []}
