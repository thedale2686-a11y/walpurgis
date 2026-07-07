import os
import sys
import datetime
import json

sys.path.append('/home/dale')
try:
    import google_helper
except ImportError:
    google_helper = None

SHEET_ID = '1zpiAkBS4DfxZsvNxCRxCBss7wS3wZ3MvGU3aJyTKd3U'
GRID_ID = 1191827488
SHEET_NAME = 'Marijuana and Concentrates Inventory V9'

def get_sheets_service():
    if not google_helper:
        raise ImportError("google_helper not found. Sheets service unavailable.")
    creds = google_helper.get_creds()
    return google_helper.build('sheets', 'v4', credentials=creds, cache_discovery=False)

def get_raw_rows(sheets_service):
    try:
        res = sheets_service.spreadsheets().values().get(
            spreadsheetId=SHEET_ID, 
            range=f"'{SHEET_NAME}'!A1:K100"
        ).execute()
        return res.get('values', [])
    except Exception as e:
        print(f"[Weed Tracker] Error fetching sheet rows: {e}")
        return []

def parse_sections(rows):
    sections = {
        'flower': {'header': 0, 'items': [], 'end': None},
        'concentrates': {'header': None, 'items': [], 'end': None},
        'edibles': {'header': None, 'items': [], 'end': None},
        'prerolls': {'header': None, 'items': [], 'end': None}
    }
    
    current_section = None
    for idx, row in enumerate(rows):
        if not row or not any(row):
            if current_section:
                sections[current_section]['end'] = idx
                current_section = None
            continue
            
        if row[0] == 'Name' and 'Strain Type' in row and 'Quantity (g)' in row:
            current_section = 'flower'
            sections['flower']['header'] = idx
            continue
        elif row[0] == 'Name' and 'Category' in row and 'Weight (g)' in row:
            current_section = 'concentrates'
            sections['concentrates']['header'] = idx
            continue
        elif row[0] == 'Product Name' and 'Type' in row and 'Quantity (Count)' in row:
            current_section = 'edibles'
            sections['edibles']['header'] = idx
            continue
        elif row[0] == 'Name' and 'Strain Type' in row and 'Quantity (Count)' in row:
            current_section = 'prerolls'
            sections['prerolls']['header'] = idx
            continue
            
        if current_section:
            sections[current_section]['items'].append(idx)
            
    return sections

LOCAL_DB = '/home/dale/.agy/brain_vault/local_weed_inventory.json'

def load_local_inventory():
    if os.path.exists(LOCAL_DB):
        try:
            with open(LOCAL_DB, 'r') as f:
                return json.load(f)
        except Exception as e:
            print(f"[Weed Tracker] Error reading local inventory: {e}")
            
    # Return default inventory if no file exists
    return {
        "flower": [
            {"name": "Blue Dream", "type": "Sativa", "quantity": "3.5", "thc": "20%", "terps": "Myrcene", "brand": "Local Dispensary", "price": "30", "date": "2026-06-16", "rating": "8.5", "notes": "Very clean head high."},
            {"name": "Granddaddy Purple", "type": "Indica", "quantity": "7.0", "thc": "18%", "terps": "Linalool", "brand": "Local Dispensary", "price": "55", "date": "2026-06-16", "rating": "9.0", "notes": "Great for sleep."}
        ],
        "concentrates": [
            {"name": "Lemon OG Live Resin", "type": "Hybrid", "weight": "1.0", "thc": "75%", "consistency": "Resin", "brand": "Local Dispensary", "price": "40", "date": "2026-06-16", "rating": "8.0", "notes": "Citrus taste."}
        ],
        "edibles": [
            {"name": "Wana Strawberry Gummies", "type": "Sativa", "count": "10", "dosage_unit": "10mg", "dosage_package": "100mg", "brand": "Wana", "price": "20", "date": "2026-06-16", "rating": "9.5", "notes": "Taste great, consistent."}
        ],
        "prerolls": [
            {"name": "Jeeter Juice Grape", "type": "Indica", "count": "5", "weight_unit": "0.5g", "infused": "Yes", "brand": "Jeeter", "price": "35", "date": "2026-06-16", "rating": "9.0", "notes": "Extremely strong."}
        ]
    }

def save_local_inventory(data):
    try:
        os.makedirs(os.path.dirname(LOCAL_DB), exist_ok=True)
        with open(LOCAL_DB, 'w') as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        print(f"[Weed Tracker] Error saving local inventory: {e}")

def get_inventory():
    try:
        sheets_service = get_sheets_service()
        rows = get_raw_rows(sheets_service)
        if not rows:
            raise Exception("No rows returned from Google Sheets")
        sections = parse_sections(rows)
        
        flower = []
        concentrates = []
        edibles = []
        prerolls = []
        
        # Parse flower
        for idx in sections['flower']['items']:
            if idx < len(rows):
                row = rows[idx]
                flower.append({
                    "name": row[0] if len(row) > 0 else "",
                    "type": row[1] if len(row) > 1 else "",
                    "quantity": row[2] if len(row) > 2 else "",
                    "thc": row[3] if len(row) > 3 else "",
                    "terps": row[4] if len(row) > 4 else "",
                    "brand": row[5] if len(row) > 5 else "",
                    "price": row[6] if len(row) > 6 else "",
                    "date": row[7] if len(row) > 7 else "",
                    "rating": row[8] if len(row) > 8 else "",
                    "notes": row[9] if len(row) > 9 else "",
                    "row_idx": idx
                })
                
        # Parse concentrates
        for idx in sections['concentrates']['items']:
            if idx < len(rows):
                row = rows[idx]
                concentrates.append({
                    "name": row[0] if len(row) > 0 else "",
                    "type": row[1] if len(row) > 1 else "",
                    "weight": row[2] if len(row) > 2 else "",
                    "thc": row[3] if len(row) > 3 else "",
                    "consistency": row[4] if len(row) > 4 else "",
                    "brand": row[5] if len(row) > 5 else "",
                    "price": row[6] if len(row) > 6 else "",
                    "date": row[7] if len(row) > 7 else "",
                    "rating": row[8] if len(row) > 8 else "",
                    "notes": row[9] if len(row) > 9 else "",
                    "row_idx": idx
                })
                
        # Parse edibles
        for idx in sections['edibles']['items']:
            if idx < len(rows):
                row = rows[idx]
                edibles.append({
                    "name": row[0] if len(row) > 0 else "",
                    "type": row[1] if len(row) > 1 else "",
                    "count": row[2] if len(row) > 2 else "",
                    "dosage_unit": row[3] if len(row) > 3 else "",
                    "dosage_package": row[4] if len(row) > 4 else "",
                    "brand": row[5] if len(row) > 5 else "",
                    "price": row[6] if len(row) > 6 else "",
                    "date": row[7] if len(row) > 7 else "",
                    "rating": row[8] if len(row) > 8 else "",
                    "notes": row[9] if len(row) > 9 else "",
                    "row_idx": idx
                })
                
        # Parse prerolls
        for idx in sections['prerolls']['items']:
            if idx < len(rows):
                row = rows[idx]
                prerolls.append({
                    "name": row[0] if len(row) > 0 else "",
                    "type": row[1] if len(row) > 1 else "",
                    "count": row[2] if len(row) > 2 else "",
                    "weight_unit": row[3] if len(row) > 3 else "",
                    "infused": row[4] if len(row) > 4 else "",
                    "brand": row[5] if len(row) > 5 else "",
                    "price": row[6] if len(row) > 6 else "",
                    "date": row[7] if len(row) > 7 else "",
                    "rating": row[8] if len(row) > 8 else "",
                    "notes": row[9] if len(row) > 9 else "",
                    "row_idx": idx
                })
                
        # Sync local cache with sheets values
        res_data = {
            "flower": flower,
            "concentrates": concentrates,
            "edibles": edibles,
            "prerolls": prerolls
        }
        save_local_inventory(res_data)
        return res_data
    except Exception as e:
        print(f"[Weed Tracker] Sheets error, using local fallback: {e}")
        return load_local_inventory()

def add_item(category, data):
    cat = category.lower().strip()
    
    # Update local inventory first
    local_data = load_local_inventory()
    if cat in local_data:
        new_item = {
            "name": data.get('name', '').strip(),
            "type": data.get('type', '').strip(),
            "brand": data.get('brand', '').strip(),
            "price": data.get('price', '').strip(),
            "date": data.get('date', '').strip() or datetime.date.today().strftime('%Y-%m-%d'),
            "rating": data.get('rating', '').strip(),
            "notes": data.get('notes', '').strip()
        }
        if cat == 'flower':
            new_item["quantity"] = data.get('quantity', '').strip()
            new_item["thc"] = data.get('thc', '').strip()
            new_item["terps"] = data.get('terps', '').strip()
        elif cat == 'concentrates':
            new_item["weight"] = data.get('weight', '').strip()
            new_item["thc"] = data.get('thc', '').strip()
            new_item["consistency"] = data.get('consistency', '').strip()
        elif cat == 'edibles':
            new_item["count"] = data.get('count', '').strip()
            new_item["dosage_unit"] = data.get('dosage_unit', '').strip()
            new_item["dosage_package"] = data.get('dosage_package', '').strip()
        elif cat == 'prerolls':
            new_item["count"] = data.get('count', '').strip()
            new_item["weight_unit"] = data.get('weight_unit', '').strip()
            new_item["infused"] = data.get('infused', '').strip()
            
        local_data[cat].append(new_item)
        save_local_inventory(local_data)
        
    # Attempt to write to Google Sheets
    try:
        sheets_service = get_sheets_service()
        rows = get_raw_rows(sheets_service)
        sections = parse_sections(rows)
        
        if cat not in sections:
            raise ValueError(f"Invalid category: {category}")
            
        sec_info = sections[cat]
        if sec_info['end'] is not None:
            insert_idx = sec_info['end']
        else:
            if sec_info['items']:
                insert_idx = sec_info['items'][-1] + 1
            else:
                insert_idx = sec_info['header'] + 1
                
        req = {
            'requests': [{
                'insertDimension': {
                    'range': {
                        'sheetId': GRID_ID,
                        'dimension': 'ROWS',
                        'startIndex': insert_idx,
                        'endIndex': insert_idx + 1
                    },
                    'inheritFromBefore': True
                }
            }]
        }
        sheets_service.spreadsheets().batchUpdate(spreadsheetId=SHEET_ID, body=req).execute()
        
        row_values = _map_data_to_row(cat, data)
        range_name = f"'{SHEET_NAME}'!A{insert_idx+1}:J{insert_idx+1}"
        sheets_service.spreadsheets().values().update(
            spreadsheetId=SHEET_ID,
            range=range_name,
            valueInputOption='USER_ENTERED',
            body={'values': [row_values]}
        ).execute()
    except Exception as e:
        print(f"[Weed Tracker] Failed to write to Sheets (local fallback active): {e}")
        
    return {"status": "success"}

def edit_item(category, original_name, data):
    cat = category.lower().strip()
    
    # Update local inventory first
    local_data = load_local_inventory()
    if cat in local_data:
        for item in local_data[cat]:
            if item.get('name', '').lower().strip() == original_name.lower().strip():
                item.update({
                    "name": data.get('name', '').strip(),
                    "type": data.get('type', '').strip(),
                    "brand": data.get('brand', '').strip(),
                    "price": data.get('price', '').strip(),
                    "date": data.get('date', '').strip() or datetime.date.today().strftime('%Y-%m-%d'),
                    "rating": data.get('rating', '').strip(),
                    "notes": data.get('notes', '').strip()
                })
                if cat == 'flower':
                    item["quantity"] = data.get('quantity', '').strip()
                    item["thc"] = data.get('thc', '').strip()
                    item["terps"] = data.get('terps', '').strip()
                elif cat == 'concentrates':
                    item["weight"] = data.get('weight', '').strip()
                    item["thc"] = data.get('thc', '').strip()
                    item["consistency"] = data.get('consistency', '').strip()
                elif cat == 'edibles':
                    item["count"] = data.get('count', '').strip()
                    item["dosage_unit"] = data.get('dosage_unit', '').strip()
                    item["dosage_package"] = data.get('dosage_package', '').strip()
                elif cat == 'prerolls':
                    item["count"] = data.get('count', '').strip()
                    item["weight_unit"] = data.get('weight_unit', '').strip()
                    item["infused"] = data.get('infused', '').strip()
                break
        save_local_inventory(local_data)
        
    # Attempt to write to Google Sheets
    try:
        sheets_service = get_sheets_service()
        rows = get_raw_rows(sheets_service)
        sections = parse_sections(rows)
        
        if cat not in sections:
            raise ValueError(f"Invalid category: {category}")
            
        target_idx = None
        for idx in sections[cat]['items']:
            if idx < len(rows) and rows[idx] and rows[idx][0].lower().strip() == original_name.lower().strip():
                target_idx = idx
                break
                
        if target_idx is not None:
            row_values = _map_data_to_row(cat, data)
            range_name = f"'{SHEET_NAME}'!A{target_idx+1}:J{target_idx+1}"
            sheets_service.spreadsheets().values().update(
                spreadsheetId=SHEET_ID,
                range=range_name,
                valueInputOption='USER_ENTERED',
                body={'values': [row_values]}
            ).execute()
    except Exception as e:
        print(f"[Weed Tracker] Failed to edit in Sheets (local fallback active): {e}")
        
    return {"status": "success"}

def delete_item(category, name):
    cat = category.lower().strip()
    
    # Update local inventory first
    local_data = load_local_inventory()
    if cat in local_data:
        local_data[cat] = [i for i in local_data[cat] if i.get('name', '').lower().strip() != name.lower().strip()]
        save_local_inventory(local_data)
        
    # Attempt to write to Google Sheets
    try:
        sheets_service = get_sheets_service()
        rows = get_raw_rows(sheets_service)
        sections = parse_sections(rows)
        
        if cat not in sections:
            raise ValueError(f"Invalid category: {category}")
            
        target_idx = None
        for idx in sections[cat]['items']:
            if idx < len(rows) and rows[idx] and rows[idx][0].lower().strip() == name.lower().strip():
                target_idx = idx
                break
                
        if target_idx is not None:
            req = {
                'requests': [{
                    'deleteDimension': {
                        'range': {
                            'sheetId': GRID_ID,
                            'dimension': 'ROWS',
                            'startIndex': target_idx,
                            'endIndex': target_idx + 1
                        }
                    }
                }]
            }
            sheets_service.spreadsheets().batchUpdate(spreadsheetId=SHEET_ID, body=req).execute()
    except Exception as e:
        print(f"[Weed Tracker] Failed to delete in Sheets (local fallback active): {e}")
        
    return {"status": "success"}

def _map_data_to_row(category, data):
    date_acq = data.get('date', '').strip()
    if not date_acq:
        date_acq = datetime.date.today().strftime('%Y-%m-%d')
        
    if category == 'flower':
        return [
            data.get('name', '').strip(),
            data.get('type', '').strip(),
            data.get('quantity', '').strip(),
            data.get('thc', '').strip(),
            data.get('terps', '').strip(),
            data.get('brand', '').strip(),
            data.get('price', '').strip(),
            date_acq,
            data.get('rating', '').strip(),
            data.get('notes', '').strip()
        ]
    elif category == 'concentrates':
        return [
            data.get('name', '').strip(),
            data.get('type', '').strip(),
            data.get('weight', '').strip(),
            data.get('thc', '').strip(),
            data.get('consistency', '').strip(),
            data.get('brand', '').strip(),
            data.get('price', '').strip(),
            date_acq,
            data.get('rating', '').strip(),
            data.get('notes', '').strip()
        ]
    elif category == 'edibles':
        return [
            data.get('name', '').strip(),
            data.get('type', '').strip(),
            data.get('count', '').strip(),
            data.get('dosage_unit', '').strip(),
            data.get('dosage_package', '').strip(),
            data.get('brand', '').strip(),
            data.get('price', '').strip(),
            date_acq,
            data.get('rating', '').strip(),
            data.get('notes', '').strip()
        ]
    elif category == 'prerolls':
        return [
            data.get('name', '').strip(),
            data.get('type', '').strip(),
            data.get('count', '').strip(),
            data.get('weight_unit', '').strip(),
            data.get('infused', '').strip(),
            data.get('brand', '').strip(),
            data.get('price', '').strip(),
            date_acq,
            data.get('rating', '').strip(),
            data.get('notes', '').strip()
        ]
    return []
