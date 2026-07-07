import os
import sys
import json
import datetime
import argparse
import time
from pathlib import Path

UI_CONFIG_FILE = '/home/dale/.agy/brain_vault/ui_config.json'
SHOPPING_FILE = '/home/dale/.agy/brain_vault/shopping_list.json'
TRACKERS_FILE = '/home/dale/.agy/brain_vault/custom_trackers.json'
PROFILE_FILE = '/home/dale/.agy/brain_vault/user_profile.json'
JOURNAL_FILE = '/home/dale/.agy/data/daily_journal.json'

def load_json(filepath, default):
    if os.path.exists(filepath):
        try:
            with open(filepath, 'r') as f:
                return json.load(f)
        except (json.JSONDecodeError, Exception):
            return default
    return default

def save_json(filepath, data):
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    with open(filepath, 'w') as f:
        json.dump(data, f, indent=2)

def cmd_grocery_list():
    items = load_json(SHOPPING_FILE, [])
    if not items:
        print("Your shopping list is empty.")
    else:
        print("Current Shopping List:")
        for item in items:
            status = "[x]" if item.get("checked") else "[ ]"
            print(f"- {status} {item.get('name')} (ID: {item.get('id')})")

def cmd_grocery_add(item_str):
    items = load_json(SHOPPING_FILE, [])
    new_items = [i.strip() for i in item_str.split(',') if i.strip()]
    if not new_items:
        print("No items specified.")
        return
    
    next_id = max([item.get("id", 0) for item in items] or [0]) + 1
    added = []
    for name in new_items:
        items.append({
            "id": next_id,
            "name": name,
            "checked": False
        })
        added.append(name)
        next_id += 1
        
    save_json(SHOPPING_FILE, items)
    print(f"Added to grocery list: {', '.join(added)}")

def cmd_grocery_clear():
    items = load_json(SHOPPING_FILE, [])
    remaining = [item for item in items if not item.get("checked")]
    save_json(SHOPPING_FILE, remaining)
    print("Cleared completed items from grocery list.")

def cmd_tracker_list():
    data = load_json(TRACKERS_FILE, {"trackers": []})
    trackers = data.get("trackers", [])
    if not trackers:
        print("No custom trackers created yet.")
    else:
        print("Custom Trackers:")
        for t in trackers:
            print(f"- {t.get('title')} (Unit: {t.get('unit')}, Logs Count: {len(t.get('logs', []))})")

def cmd_tracker_create(title, unit):
    data = load_json(TRACKERS_FILE, {"trackers": []})
    trackers = data.get("trackers", [])
    
    # Check duplicate
    if any(t.get("title").lower() == title.lower() for t in trackers):
        print(f"Tracker '{title}' already exists.")
        return
        
    next_id = max([t.get("id", 0) for t in trackers] or [0]) + 1
    trackers.append({
        "id": next_id,
        "title": title,
        "unit": unit,
        "created_at": datetime.datetime.now().strftime("%Y-%m-%d"),
        "logs": []
    })
    save_json(TRACKERS_FILE, data)
    print(f"Created custom tracker '{title}' with unit '{unit}'.")

def cmd_tracker_log(title, value):
    data = load_json(TRACKERS_FILE, {"trackers": []})
    trackers = data.get("trackers", [])
    
    target = None
    for t in trackers:
        if t.get("title").lower() == title.lower():
            target = t
            break
            
    if not target:
        print(f"Tracker '{title}' not found. Create it first.")
        return
        
    try:
        val = float(value)
    except ValueError:
        val = value # Keep string if not numeric
        
    log_entry = {
        "time": datetime.datetime.now().strftime("%I:%M %p"),
        "value": val
    }
    target.setdefault("logs", []).append(log_entry)
    save_json(TRACKERS_FILE, data)
    print(f"Logged {val} {target.get('unit')} to '{target.get('title')}'.")

def cmd_profile_get():
    profile = load_json(PROFILE_FILE, {"weather_city": "Cleveland", "zodiac_sign": "Scorpio"})
    print("User Profile Info:")
    print(f"- Weather Location (City): {profile.get('weather_city')}")
    print(f"- Zodiac Sign: {profile.get('zodiac_sign')}")

def cmd_profile_set(city, zodiac):
    profile = load_json(PROFILE_FILE, {"weather_city": "Cleveland", "zodiac_sign": "Scorpio"})
    if city:
        profile["weather_city"] = city
    if zodiac:
        profile["zodiac_sign"] = zodiac
    save_json(PROFILE_FILE, profile)
    print("User profile updated:")
    if city:
        print(f"- City: {city}")
    if zodiac:
        print(f"- Zodiac: {zodiac}")

def cmd_profile_toggle_module(module_key, show_str):
    config = load_json(UI_CONFIG_FILE, {
        "show_pet": True, "show_stash": True, "show_gallery": True, "show_sharing": True,
        "show_shopping": True, "show_trackers": True, "show_weather": True
    })
    
    show = show_str.lower() in ['true', 'yes', '1', 'on']
    config[module_key] = show
    save_json(UI_CONFIG_FILE, config)
    print(f"UI Configuration updated: {module_key} set to {show}")

def cmd_horoscope():
    profile = load_json(PROFILE_FILE, {"weather_city": "Cleveland", "zodiac_sign": "Scorpio"})
    zodiac = profile.get("zodiac_sign", "Scorpio").lower()
    
    horoscope_messages = {
        "aries": "A burst of creative energy pushes you to tackle long-standing technical blockages. Trust your instincts on resource management.",
        "taurus": "Compartmentalization is key today. Keep family and work items clearly separated in your dashboard to maintain focus.",
        "gemini": "Communication channels are highly active. Be direct and blunt when defining shared objectives with friends or collaborators.",
        "cancer": "A good day to balance your checkbooks and update the grocery list. Focus on solidifying foundation code blocks.",
        "leo": "Your charismatic persona shines. Take the lead on orchestrating sandbox builds and deploying your dream-mode ideas.",
        "virgo": "Look beneath the surface. Run background diagnostics on your local database files. An optimization opportunity awaits.",
        "libra": "Harmonious team alignment is possible. Sync calendars and chores with household peers; they will respect your structure.",
        "scorpio": "Intensity drives your productivity. Dive deep into complex refactoring or weed stash calculations today. The results will wow.",
        "sagittarius": "Your vision is broad, but don't lose track of daily chores. Complete small daily quests before tackling epic sandbox goals.",
        "capricorn": "Steady progress wins the day. A long-running task or sandbox script is nearing successful compilation. Keep monitor active.",
        "aquarius": "Innovation calls. Modify the dashboard layout to fit your flow and try designing custom widgets using theme aesthetics.",
        "pisces": "Listen to your auxiliary signals. An email or notification holds a key action item. Draft a structured, casual response."
    }
    
    h_msg = horoscope_messages.get(zodiac, "Align your personal console filters. Focus on consolidating digital workflows today.")
    today_str = datetime.date.today().strftime("%B %d, %Y")
    print(f"Daily Horoscope for {zodiac.capitalize()} ({today_str}):\n{h_msg}")


def cmd_journal_add(entry_text):
    entries = load_json(JOURNAL_FILE, []) 
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    entries.append({"timestamp": timestamp, "entry": entry_text})
    save_json(JOURNAL_FILE, entries) 
    print(f"Journal entry added: {timestamp}")

def cmd_journal_list():
    entries = load_json(JOURNAL_FILE, []) 
    if not entries:
        print("No journal entries yet.")
    else:
        print("Daily Journal Entries:")
        for entry in entries:
            # Corrected f-string for printing dict values
            print(f"{entry.get('timestamp')} - {entry.get('entry')}")

def cmd_image_generate(prompt, output_path):
    import os
    import json
    import urllib.request
    import urllib.error
    import base64
    
    # Load .env
    env_path = "/home/dale/.agy/core/.env"
    if os.path.exists(env_path):
        try:
            with open(env_path, "r") as f:
                for line in f:
                    if "=" in line and not line.strip().startswith("#"):
                        k, v = line.strip().split("=", 1)
                        os.environ[k.strip()] = v.strip().strip("'").strip('"')
        except Exception:
            pass
            
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        print("Error: No API key found in environment.")
        return
        
    url = f"https://generativelanguage.googleapis.com/v1beta/models/imagen-4.0-generate-001:predict?key={api_key}"
    
    payload = {
        "instances": [
            {
                "prompt": prompt
            }
        ],
        "parameters": {
            "sampleCount": 1,
            "outputMimeType": "image/png",
            "aspectRatio": "1:1"
        }
    }
    
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    
    try:
        print(f"[*] Calling Imagen 4 API for prompt: '{prompt}'...")
        with urllib.request.urlopen(req) as response:
            res_data = json.loads(response.read().decode("utf-8"))
            predictions = res_data.get("predictions", [])
            if predictions:
                img_b64 = predictions[0].get("bytesBase64Encoded")
                if img_b64:
                    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
                    with open(output_path, "wb") as f:
                        f.write(base64.b64decode(img_b64))
                    print(f"[+] Success! Image generated and saved to {output_path}")
                else:
                    print("[-] Error: bytesBase64Encoded not found in response.")
            else:
                print(f"[-] Error: no predictions found in response: {res_data}")
    except urllib.error.HTTPError as e:
        print(f"[-] HTTP Error: {e.code} - {e.read().decode('utf-8')}")
    except Exception as e:
        print(f"[-] Exception: {e}")

def main():
    parser = argparse.ArgumentParser(description="AGYD Console CLI Helper")
    subparsers = parser.add_subparsers(dest="command", help="sub-command help")
    
    # grocery-list
    subparsers.add_parser("grocery-list")
    
    # grocery-add
    p_gadd = subparsers.add_parser("grocery-add")
    p_gadd.add_argument("items", help="Comma-separated items to add")
    
    # grocery-clear
    subparsers.add_parser("grocery-clear")
    
    # tracker-list
    subparsers.add_parser("tracker-list")
    
    # tracker-create
    p_tcreate = subparsers.add_parser("tracker-create")
    p_tcreate.add_argument("title", help="Tracker title")
    p_tcreate.add_argument("--unit", default="count", help="Tracker unit")
    
    # tracker-log
    p_tlog = subparsers.add_parser("tracker-log")
    p_tlog.add_argument("title", help="Tracker title")
    p_tlog.add_argument("value", help="Logged progress value")
    
    # profile-get
    subparsers.add_parser("profile-get")
    
    # profile-set
    p_pset = subparsers.add_parser("profile-set")
    p_pset.add_argument("--city")
    p_pset.add_argument("--zodiac")
    
    # profile-toggle-module
    p_ptoggle = subparsers.add_parser("profile-toggle-module")
    p_ptoggle.add_argument("module_key")
    p_ptoggle.add_argument("show_str")
    
    # horoscope
    subparsers.add_parser("horoscope")
    
    # agent-status
    subparsers.add_parser("agent-status", help="Print the current status and active anomalies of the Antigravity Agent.")
    
    # journal-add
    p_jadd = subparsers.add_parser("journal-add", help="Add a new journal entry")
    p_jadd.add_argument("entry", help="The journal entry text")
    
    # journal-list
    subparsers.add_parser("journal-list", help="List all journal entries")

    # image-generate
    p_igen = subparsers.add_parser("image-generate", help="Generate an image using the Gemini API")
    p_igen.add_argument("prompt", help="Prompt describing the image")
    p_igen.add_argument("--output", required=True, help="Output path for the generated PNG image")
    
    args = parser.parse_args()
    
    if args.command == "grocery-list":
        cmd_grocery_list()
    elif args.command == "grocery-add":
        cmd_grocery_add(args.items)
    elif args.command == "grocery-clear":
        cmd_grocery_clear()
    elif args.command == "tracker-list":
        cmd_tracker_list()
    elif args.command == "tracker-create":
        cmd_tracker_create(args.title, args.unit)
    elif args.command == "tracker-log":
        cmd_tracker_log(args.title, args.value)
    elif args.command == "profile-get":
        cmd_profile_get()
    elif args.command == "profile-set":
        cmd_profile_set(args.city, args.zodiac)
    elif args.command == "profile-toggle-module":
        cmd_profile_toggle_module(args.module_key, args.show_str)
    elif args.command == "horoscope":
        cmd_horoscope()
    elif args.command == "agent-status":
        _print_agent_status()
    elif args.command == "journal-add":
        cmd_journal_add(args.entry)
    elif args.command == "journal-list":
        cmd_journal_list()
    elif args.command == "image-generate":
        cmd_image_generate(args.prompt, args.output)
    else:
        parser.print_help()

# --- Agent Status Management (New Section) ---
AGENT_STATUS_LOG_PATH = Path("/home/dale/.agy/core/agent_status.json")

def _print_agent_status():
    if not AGENT_STATUS_LOG_PATH.exists():
        print("Agent status file not found. Agent may not be running or has not reported status yet.")
        return

    try:
        with open(AGENT_STATUS_LOG_PATH, 'r') as f:
            status_data = json.load(f)

        last_update_str = time.ctime(status_data['last_update'])
        print(f"\n--- Antigravity Agent Status (Last Update: {last_update_str}) ---")
        print(f"Agent Health: {status_data['agent_health'].upper()}")
        print(f"Active Anomalies ({len(status_data['active_anomalies'])}):")
        if status_data["active_anomalies"]:
            for i, anomaly in enumerate(status_data["active_anomalies"]):
                print(f"  {i+1}. Observable: {anomaly.get('observable_id', 'N/A')} ({anomaly.get('anomaly_type', 'N/A')})")
                print(f"     Severity: {anomaly.get('severity', 'N/A').upper()}")
                print(f"     Description: {anomaly.get('description', 'N/A')}")
                if anomaly.get("suggested_actions"):
                    print("     Suggested Actions:")
                    for action in anomaly["suggested_actions"]:
                        print(f"       - {action}")
        else:
            print("  None.\n")
        print("--------------------------------------------------")

    except json.JSONDecodeError:
        print(f"Error: Corrupt agent status file at {AGENT_STATUS_LOG_PATH}. Delete it and restart agent if needed.")
    except Exception as e:
        print(f"An unexpected error occurred reading agent status: {e}")

if __name__ == "__main__":
    main()
