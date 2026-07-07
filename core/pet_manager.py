import os
import json
import time
import datetime

STATE_FILE = '/home/dale/.agy/brain_vault/digital_pet.json'

def load_state():
    # Ensure directory exists
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    
    default_chores = [
        {"id": 1, "title": "🦆 Feed & Water Ducks (Brooder)", "scheduled": "08:00", "completed": False, "token_reward": 10},
        {"id": 2, "title": "🐥 Feed & Water Chicks (Brooder)", "scheduled": "08:15", "completed": False, "token_reward": 10},
        {"id": 3, "title": "🐔 Feed & Water Established Chickens (Coop)", "scheduled": "08:30", "completed": False, "token_reward": 10},
        {"id": 4, "title": "🥚 Collect Eggs from Coop", "scheduled": "17:00", "completed": False, "token_reward": 10},
        {"id": 5, "title": "🐈 Feed the Cat", "scheduled": "07:00", "completed": False, "token_reward": 10}
    ]
    
    default_state = {
        "tokens": 20,
        "pet": {
            "name": "Tama",
            "skin": "duck",
            "fullness": 80,  # 0-100 (high is good, low is hungry)
            "happiness": 80, # 0-100
            "energy": 80,    # 0-100
            "health": 100,   # 0-100
            "status": "Happy",
            "last_update": time.time()
        },
        "chores": default_chores,
        "last_reset_date": datetime.date.today().isoformat()
    }
    
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, 'r') as f:
                state = json.load(f)
                
            # Perform daily reset of chores
            current_date = datetime.date.today().isoformat()
            if state.get("last_reset_date") != current_date:
                state["last_reset_date"] = current_date
                for chore in state.get("chores", []):
                    chore["completed"] = False
                    
            # Apply time-based decay to pet stats
            state = apply_decay(state)
            save_state(state)
            return state
        except Exception as e:
            print(f"[Pet Manager] Error loading state: {e}")
            return default_state
    else:
        save_state(default_state)
        return default_state

def save_state(state):
    try:
        with open(STATE_FILE, 'w') as f:
            json.dump(state, f, indent=2)
    except Exception as e:
        print(f"[Pet Manager] Error saving state: {e}")

def apply_decay(state):
    pet = state.get("pet", {})
    last_update = pet.get("last_update", time.time())
    now = time.time()
    
    elapsed_hours = (now - last_update) / 3600.0
    if elapsed_hours <= 0:
        pet["last_update"] = now
        return state
        
    # Decay rates per hour
    fullness_decay = 4.0     # -4 fullness per hour
    happiness_decay = 3.0    # -3 happiness per hour
    energy_decay = 2.5       # -2.5 energy per hour
    
    # Calculate new values
    fullness = max(0.0, float(pet.get("fullness", 80)) - (fullness_decay * elapsed_hours))
    happiness = max(0.0, float(pet.get("happiness", 80)) - (happiness_decay * elapsed_hours))
    energy = max(0.0, float(pet.get("energy", 80)) - (energy_decay * elapsed_hours))
    
    # Health decays if fullness, happiness, or energy is extremely low
    health_decay = 0.0
    if fullness < 20:
        health_decay += 5.0 * elapsed_hours
    if happiness < 20:
        health_decay += 2.0 * elapsed_hours
    if energy < 15:
        health_decay += 3.0 * elapsed_hours
        
    health = max(0.0, float(pet.get("health", 100)) - health_decay)
    
    # If energy is low, sleeping restores energy
    pet["fullness"] = round(fullness, 1)
    pet["happiness"] = round(happiness, 1)
    pet["energy"] = round(energy, 1)
    pet["health"] = round(health, 1)
    pet["last_update"] = now
    
    # Update status string
    if health < 30:
        pet["status"] = "Sick"
    elif fullness < 30:
        pet["status"] = "Hungry"
    elif happiness < 30:
        pet["status"] = "Bored"
    elif energy < 30:
        pet["status"] = "Tired"
    else:
        pet["status"] = "Happy"
        
    state["pet"] = pet
    return state

def perform_pet_action(action, param=None):
    state = load_state()
    pet = state["pet"]
    tokens = state["tokens"]
    
    if action == "feed":
        if tokens < 10:
            return {"error": "Not enough tokens! Feeding costs 10 tokens."}
        state["tokens"] -= 10
        pet["fullness"] = min(100.0, float(pet["fullness"]) + 25.0)
        # Feeding restores a tiny bit of health too
        pet["health"] = min(100.0, float(pet["health"]) + 5.0)
        
    elif action == "play":
        if tokens < 15:
            return {"error": "Not enough tokens! Playing costs 15 tokens."}
        state["tokens"] -= 15
        pet["happiness"] = min(100.0, float(pet["happiness"]) + 30.0)
        pet["energy"] = max(0.0, float(pet["energy"]) - 10.0) # playing tires them out
        
    elif action == "sleep":
        if tokens < 5:
            return {"error": "Not enough tokens! Sleeping costs 5 tokens."}
        state["tokens"] -= 5
        pet["energy"] = min(100.0, float(pet["energy"]) + 40.0)
        pet["fullness"] = max(0.0, float(pet["fullness"]) - 8.0) # sleep digests food
        
    elif action == "clean":
        if tokens < 8:
            return {"error": "Not enough tokens! Medicine/Clean costs 8 tokens."}
        state["tokens"] -= 8
        pet["health"] = min(100.0, float(pet["health"]) + 35.0)
        pet["happiness"] = min(100.0, float(pet["happiness"]) + 5.0)
        
    elif action == "change_skin":
        if not param:
            return {"error": "No skin specified."}
        pet["skin"] = param
        
    elif action == "rename":
        if not param:
            return {"error": "No name specified."}
        pet["name"] = param[:15]
        
    else:
        return {"error": f"Unknown action: {action}"}
        
    # Re-evaluate status
    state = apply_decay(state)
    save_state(state)
    return state

def add_chore(title, scheduled, token_reward=10):
    state = load_state()
    chores = state.get("chores", [])
    
    # Generate unique ID
    new_id = 1
    if chores:
        new_id = max(c["id"] for c in chores) + 1
        
    new_chore = {
        "id": new_id,
        "title": title.strip(),
        "scheduled": scheduled.strip() if scheduled else "",
        "completed": False,
        "token_reward": int(token_reward) if token_reward else 10
    }
    
    chores.append(new_chore)
    state["chores"] = chores
    save_state(state)
    return state

def delete_chore(chore_id):
    state = load_state()
    chores = state.get("chores", [])
    
    # Filter out chore
    state["chores"] = [c for c in chores if c["id"] != int(chore_id)]
    save_state(state)
    return state

def toggle_chore(chore_id, is_completed):
    state = load_state()
    chores = state.get("chores", [])
    
    found = False
    for chore in chores:
        if chore["id"] == int(chore_id):
            # If state changed, adjust tokens
            if chore["completed"] != is_completed:
                chore["completed"] = is_completed
                reward = chore.get("token_reward", 10)
                if is_completed:
                    state["tokens"] += reward
                else:
                    state["tokens"] = max(0, state["tokens"] - reward)
            found = True
            break
            
    if not found:
        return {"error": "Chore not found."}
        
    save_state(state)
    return state
