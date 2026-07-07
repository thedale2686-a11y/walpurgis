import os
import json
import gzip
import base64

def decompress_file(input_path, output_path):
    """
    Decompresses/de-serializes a compiled memory packet back to its original markdown representation.
    """
    if not os.path.exists(input_path):
        raise FileNotFoundError(f"Input file not found: {input_path}")
        
    with open(input_path, "r", encoding="utf-8") as f:
        dsp = json.load(f)
        
    compressed_body_b64 = dsp.get("compressed_body")
    if not compressed_body_b64:
        raise ValueError("No compressed body found in packet")
        
    compressed_bytes = base64.b64decode(compressed_body_b64)
    original_bytes = gzip.decompress(compressed_bytes)
    original_content = original_bytes.decode("utf-8")
    
    # Ensure target directory exists
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(original_content)
        
    return original_content

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 3:
        print("Usage: python3 memory_decompiler.py <input_file> <output_file>")
        sys.exit(1)
    decompress_file(sys.argv[1], sys.argv[2])
