#!/usr/bin/env python3
import os
import sys
import json
import subprocess
import socket
import threading
import time
import re
import requests
from urllib.parse import parse_qs, urlparse
from http.server import BaseHTTPRequestHandler, HTTPServer

CONFIG_PATH = "/home/dale/.config/agent_web_chat.json"
WEB_DIR = "/home/dale/agent_web"
AGY_PATH = "/home/dale/.local/bin/agy"
FORGE_PATH = "/home/dale/bin/forge"
FORGE_REQUESTS_DIR = "/home/dale/.agy/data/forge/requests"
FORGE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def list_pending_forge_requests(since_ts=None):
    results = []
    if not os.path.isdir(FORGE_REQUESTS_DIR):
        return results
    for fname in os.listdir(FORGE_REQUESTS_DIR):
        if not fname.endswith(".json"):
            continue
        fpath = os.path.join(FORGE_REQUESTS_DIR, fname)
        try:
            if since_ts is not None and os.path.getmtime(fpath) < since_ts:
                continue
            with open(fpath) as f:
                req = json.load(f)
        except Exception:
            continue
        if req.get("status") == "proposed":
            results.append(req)
    results.sort(key=lambda r: r.get("created", ""))
    return results

def get_local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('10.254.254.254', 1))
        IP = s.getsockname()[0]
    except Exception:
        IP = '127.0.0.1'
    finally:
        s.close()
    return IP

def get_tailscale_ip():
    try:
        res = subprocess.run(["tailscale", "ip", "-4"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=3)
        ip = res.stdout.strip()
        if ip and res.returncode == 0:
            return ip
    except Exception:
        pass
    return None

def load_config():
    if not os.path.exists(CONFIG_PATH):
        # Create default config if missing
        default_config = {"port": 8080, "access_password": "antigravity123"}
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        with open(CONFIG_PATH, "w") as f:
            json.dump(default_config, f, indent=2)
        return default_config
    try:
        with open(CONFIG_PATH, "r") as f:
            return json.load(f)
    except Exception as e:
        print(f"Error loading config: {e}")
        return {"port": 8080, "access_password": "antigravity123"}

# Global variable to track ADB device tunnel status
adb_status = {
    "state": "no_device",  # 'no_device', 'connected', 'unauthorized', 'error'
    "devices": [],
    "last_check": 0
}

public_url = ""
last_opened_url = ""
PORT = load_config().get("port", 8080)

def trigger_adb_open(url):
    global last_opened_url
    if not url or url == last_opened_url:
        return
        
    try:
        # Check if any device is connected
        res = subprocess.run(["adb", "devices"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=5)
        lines = res.stdout.splitlines()
        has_device = False
        for line in lines[1:]:
            if line.strip() and not line.startswith("*"):
                parts = line.split()
                if len(parts) >= 2 and parts[1] == "device":
                    has_device = True
                    break
                    
        if has_device:
            print(f"ADB: Opening URL on connected phone: {url}")
            # Launch default browser on Android with the URL
            subprocess.run([
                "adb", "shell", "am", "start", 
                "-a", "android.intent.action.VIEW", 
                "-d", url
            ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5)
            last_opened_url = url
            
        # Save the url to a local file for the user (always, if desktop exists)
        desktop_path = "/home/dale/Desktop"
        if os.path.exists(desktop_path):
            with open(os.path.join(desktop_path, "agent_tunnel_url.txt"), "w") as f:
                f.write(f"Antigravity Remote URL:\n{url}\n\nLast updated: {time.asctime()}\n")
            print("Saved URL to /home/dale/Desktop/agent_tunnel_url.txt")
            # Discord notifications disabled by request
            # try:
            #     subprocess.run(["python3", "/home/dale/send_discord.py", f"Remote URL updated: {url}"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            #     print(f"Sent Discord notification for new URL: {url}")
            # except Exception as de:
            #     print(f"Error sending Discord notification: {de}")
            pass
            
        if has_device:
            print(f"ADB: Opening URL on connected phone: {url}")
            # Launch default browser on Android with the URL
            subprocess.run([
                "adb", "shell", "am", "start", 
                "-a", "android.intent.action.VIEW", 
                "-d", url
            ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5)
            last_opened_url = url
            
    except Exception as e:
        print(f"Error triggering ADB open: {e}")

def adb_reverse_loop():
    global adb_status, last_opened_url
    print("Starting ADB reverse tunnel daemon thread...")
    had_device = False
    while True:
        try:
            # Check devices using adb
            res = subprocess.run(["adb", "devices"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=5)
            if res.returncode != 0:
                adb_status["state"] = "error"
                adb_status["devices"] = []
                time.sleep(10)
                continue
                
            lines = res.stdout.splitlines()
            found_devices = []
            has_unauthorized = False
            has_authorized = False
            
            for line in lines[1:]:
                line = line.strip()
                if line and not line.startswith("*"):
                    parts = line.split()
                    if len(parts) >= 2:
                        dev_id, dev_state = parts[0], parts[1]
                        found_devices.append({"id": dev_id, "state": dev_state})
                        if dev_state == "device":
                            has_authorized = True
                        elif dev_state == "unauthorized":
                            has_unauthorized = True
            
            adb_status["devices"] = found_devices
            adb_status["last_check"] = time.time()
            
            if has_authorized:
                adb_status["state"] = "connected"
                # If we just connected a phone, reset last_opened_url to force push the current URL
                if not had_device:
                    last_opened_url = ""
                    if public_url:
                        trigger_adb_open(public_url)
                had_device = True
                
                # Run reverse port forward for all authorized devices
                for dev in found_devices:
                    if dev["state"] == "device":
                        subprocess.run(["adb", "-s", dev["id"], "reverse", f"tcp:{PORT}", f"tcp:{PORT}"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5)
            elif has_unauthorized:
                adb_status["state"] = "unauthorized"
                had_device = False
            else:
                adb_status["state"] = "no_device"
                had_device = False
                
        except FileNotFoundError:
            adb_status["state"] = "error"
            adb_status["devices"] = []
            time.sleep(30)
            continue
        except Exception as e:
            print(f"Error in adb loop: {e}")
            adb_status["state"] = "error"
            
        time.sleep(5)

def tunnel_loop():
    global public_url
    cloudflared = os.path.expanduser("~/.local/bin/cloudflared")
    print(f"Starting Cloudflare Tunnel thread...")
    while True:
        try:
            cmd = [cloudflared, "tunnel", "--url", f"http://localhost:{PORT}", "--no-autoupdate"]
            process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

            for line in iter(process.stdout.readline, ''):
                if not line:
                    break
                sys.stdout.write(f"[Tunnel] {line}")
                sys.stdout.flush()
                # cloudflared prints: https://<random>.trycloudflare.com
                match = re.search(r'https://[a-zA-Z0-9\-]+\.trycloudflare\.com', line)
                if match:
                    url = match.group(0)
                    public_url = url
                    print(f"[Tunnel] Public URL: {public_url}")
                    trigger_adb_open(public_url)

            process.wait()
            print("Tunnel process ended. Restarting in 10 seconds...")
            public_url = ""
            time.sleep(10)
        except Exception as e:
            print(f"Error in tunnel thread: {e}")
            public_url = ""
            time.sleep(10)

class AgentWebHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Redirect request logs to stdout for systemd / journalctl
        sys.stdout.write("%s - - [%s] %s\n" % (self.address_string(), self.log_date_time_string(), format%args))

    def check_auth(self):
        config = load_config()
        expected_pass = config.get("access_password", "")
        if not expected_pass:
            return True # No password set, allow access
            
        auth_header = self.headers.get("X-Access-Token")
        return auth_header == expected_pass

    def send_error_json(self, status_code, message):
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(json.dumps({"error": message}).encode("utf-8"))

    def do_OPTIONS(self):
        # Handle CORS preflight request
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Access-Token")
        self.end_headers()

    def do_GET(self):
        parsed_url = urlparse(self.path)
        path = parsed_url.path
        
        # Route API: Status
        if path == "/api/status":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            cfg = load_config()
            port = cfg.get("port", 8080)
            ts_ip = get_tailscale_ip()
            status_data = {
                "status": "online",
                "local_ip": get_local_ip(),
                "public_url": public_url,
                "tailscale_url": f"http://{ts_ip}:{port}" if ts_ip else None,
                "tailscale_ip": ts_ip,
                "port": port,
                "requires_auth": bool(cfg.get("access_password")),
                "adb": {
                    "state": adb_status["state"],
                    "devices": adb_status["devices"]
                }
            }
            self.wfile.write(json.dumps(status_data).encode("utf-8"))
            return

        # Route API: Forge pending proposals (any channel: cli, termly, gdrive)
        if path == "/api/forge/pending":
            if not self.check_auth():
                self.send_error_json(401, "Unauthorized: Invalid Access Token")
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps({"requests": list_pending_forge_requests()}).encode("utf-8"))
            return

        # Route API: Jarvis status (no auth needed for polling)
        if path == "/api/jarvis":
            try:
                r = requests.get("http://localhost:9090/status", timeout=2)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(r.content)
            except Exception:
                body = json.dumps({"state": "offline"}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(body)
            return

        # Serve static files
        if path == "/":
            path = "/index.html"
            
        file_path = os.path.join(WEB_DIR, path.lstrip("/"))
        
        # Security check: prevent directory traversal
        if not os.path.abspath(file_path).startswith(os.path.abspath(WEB_DIR)):
            self.send_error_json(403, "Access Denied")
            return
            
        if os.path.exists(file_path) and os.path.isfile(file_path):
            # Determine content type
            content_type = "text/plain"
            if file_path.endswith(".html"):
                content_type = "text/html"
            elif file_path.endswith(".css"):
                content_type = "text/css"
            elif file_path.endswith(".js"):
                content_type = "application/javascript"
            elif file_path.endswith(".json"):
                content_type = "application/json"
            elif file_path.endswith(".png"):
                content_type = "image/png"
            elif file_path.endswith(".svg"):
                content_type = "image/svg+xml"
            elif file_path.endswith(".ico"):
                content_type = "image/x-icon"
                
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.end_headers()
            with open(file_path, "rb") as f:
                self.wfile.write(f.read())
        else:
            # Fallback to index.html for SPA routing if requested, otherwise 404
            self.send_response(404)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"404 Not Found")

    def do_POST(self):
        parsed_url = urlparse(self.path)
        path = parsed_url.path
        
        # All POST requests require authentication
        if not self.check_auth():
            self.send_error_json(401, "Unauthorized: Invalid Access Token")
            return
            
        # Get content length
        content_length = int(self.headers.get('Content-Length', 0))
        post_data = self.rfile.read(content_length).decode('utf-8')
        
        try:
            req_body = json.loads(post_data) if post_data else {}
        except Exception:
            self.send_error_json(400, "Invalid JSON payload")
            return
            
        if path == "/api/chat":
            prompt = req_body.get("prompt", "").strip()
            image_data = req_body.get("image", "").strip()
            
            if not prompt and not image_data:
                self.send_error_json(400, "Prompt or image is required")
                return
                
            files_payload = []
            temp_img_path = None
            if image_data:
                import base64
                try:
                    if "," in image_data:
                        image_data = image_data.split(",", 1)[1]
                    decoded_img = base64.b64decode(image_data)
                    
                    uploads_dir = "/home/dale/agent_web/uploads"
                    os.makedirs(uploads_dir, exist_ok=True)
                    
                    temp_img_path = os.path.join(uploads_dir, "temp_phone_upload.jpg")
                    with open(temp_img_path, "wb") as img_f:
                        img_f.write(decoded_img)
                        
                    files_payload.append({
                        "type": "image",
                        "path": temp_img_path,
                        "name": "temp_phone_upload.jpg"
                    })
                except Exception as e:
                    print(f"Error saving uploaded image: {e}")
            
            # Forward to Flask on port 5000 for fast direct routing
            flask_url = "http://127.0.0.1:5000/api/chat"
            flask_payload = {
                "message": prompt,
                "files": files_payload
            }
            
            chat_start_ts = time.time() - 1
            flask_success = False
            flask_response_data = None
            
            try:
                import urllib.request
                import urllib.error
                
                req = urllib.request.Request(
                    flask_url,
                    data=json.dumps(flask_payload).encode('utf-8'),
                    headers={'Content-Type': 'application/json'}
                )
                with urllib.request.urlopen(req, timeout=300) as response:
                    flask_res = json.loads(response.read().decode('utf-8'))
                    
                flask_response_data = {
                    "stdout": flask_res.get("response", ""),
                    "stderr": "",
                    "exit_code": 0,
                    "forge_pending": list_pending_forge_requests(since_ts=chat_start_ts)
                }
                flask_success = True
            except Exception as e:
                print(f"[!] Flask forwarding failed: {e}. Falling back to stateful CLI loop.")
                
            if flask_success:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(json.dumps(flask_response_data).encode("utf-8"))
                return
                
            # FALLBACK: run agy CLI if Flask is offline
            if temp_img_path:
                image_ref = f"\n\n[Image attached: {temp_img_path}]"
                prompt = (prompt + image_ref).strip()
                
            cmd = [AGY_PATH, "--dangerously-skip-permissions", "--continue", "--print", "--prompt", prompt]

            print(f"Executing Fallback CLI: {' '.join(cmd)}")
            try:
                chat_start_ts = time.time() - 1
                res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd="/home/dale", timeout=300)

                response_data = {
                    "stdout": res.stdout,
                    "stderr": res.stderr,
                    "exit_code": res.returncode,
                    "forge_pending": list_pending_forge_requests(since_ts=chat_start_ts)
                }

                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(json.dumps(response_data).encode("utf-8"))
            except subprocess.TimeoutExpired:
                self.send_error_json(504, "Subprocess timed out after 5 minutes")
            except Exception as e:
                self.send_error_json(500, f"Failed to run agent command: {str(e)}")
                
        elif path == "/api/jarvis":
            action = req_body.get("action", "")
            jarvis_path = "/activate" if action == "activate" else "/deactivate"
            try:
                r = requests.post(f"http://localhost:9090{jarvis_path}", timeout=3)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(r.content)
            except Exception as e:
                self.send_error_json(503, f"Jarvis control unavailable: {e}")

        elif path == "/api/forge/approve":
            req_id = str(req_body.get("id", "")).strip()
            if not req_id or not FORGE_ID_RE.match(req_id):
                self.send_error_json(400, "valid id is required")
                return
            cmd = [FORGE_PATH, "approve", req_id]
            print(f"Executing: {' '.join(cmd)}")
            try:
                res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=300)
                response_data = {"stdout": res.stdout, "stderr": res.stderr, "exit_code": res.returncode}
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(json.dumps(response_data).encode("utf-8"))
            except subprocess.TimeoutExpired:
                self.send_error_json(504, "forge approve timed out after 5 minutes")
            except Exception as e:
                self.send_error_json(500, f"Failed to run forge approve: {str(e)}")

        elif path == "/api/forge/deny":
            req_id = str(req_body.get("id", "")).strip()
            reason = str(req_body.get("reason", "")).strip() or "denied via web UI"
            if not req_id or not FORGE_ID_RE.match(req_id):
                self.send_error_json(400, "valid id is required")
                return
            cmd = [FORGE_PATH, "deny", req_id, reason]
            print(f"Executing: {' '.join(cmd)}")
            try:
                res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=30)
                response_data = {"stdout": res.stdout, "stderr": res.stderr, "exit_code": res.returncode}
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(json.dumps(response_data).encode("utf-8"))
            except Exception as e:
                self.send_error_json(500, f"Failed to run forge deny: {str(e)}")

        elif path == "/api/reset":
            cmd = [AGY_PATH, "--dangerously-skip-permissions", "--print", "--prompt", "Initialize a fresh conversation. Introduce yourself briefly."]
            print(f"Executing: {' '.join(cmd)}")
            try:
                res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd="/home/dale")
                
                response_data = {
                    "stdout": res.stdout,
                    "stderr": res.stderr,
                    "exit_code": res.returncode
                }
                
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(json.dumps(response_data).encode("utf-8"))
            except Exception as e:
                self.send_error_json(500, f"Failed to reset agent session: {str(e)}")
        else:
            self.send_error_json(404, "Endpoint not found")

def main():
    # Start the ADB reverse port forwarding background loop
    adb_thread = threading.Thread(target=adb_reverse_loop, daemon=True)
    adb_thread.start()

    # Start the SSH localhost.run tunnel loop
    tunnel_thread = threading.Thread(target=tunnel_loop, daemon=True)
    tunnel_thread.start()

    port = PORT
    
    server_address = ('', port)
    httpd = HTTPServer(server_address, AgentWebHandler)
    
    local_ip = get_local_ip()
    print("=" * 60)
    print(" Antigravity Remote Web Chat Server")
    print(f" Port: {port}")
    print(f" Local Loopback: http://localhost:{port}")
    print(f" LAN IP Address: http://{local_ip}:{port}")
    print(f" Static Files Directory: {WEB_DIR}")
    print("=" * 60)
    
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server.")
        httpd.server_close()
        sys.exit(0)

if __name__ == "__main__":
    main()
