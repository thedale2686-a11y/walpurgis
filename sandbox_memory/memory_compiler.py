import os
import json
import gzip
import base64
import re

def parse_markdown(content):
    """
    Parses simple Markdown structure to extract key metadata and assertions.
    """
    metadata = {}
    claims = []
    
    # Extract date/title from first header
    title_match = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
    if title_match:
        metadata["title"] = title_match.group(1).strip()
        # Look for date patterns in the title (like YYYY-MM-DD)
        date_match = re.search(r"\d{4}-\d{2}-\d{2}", metadata["title"])
        if date_match:
            metadata["date"] = date_match.group(0)
            
    # Extract bold key-value pairs as metadata fields
    kv_matches = re.finditer(r"\*\*(.+?):\*\*\s*(.+)$", content, re.MULTILINE)
    for m in kv_matches:
        k = m.group(1).strip().lower().replace(" ", "_")
        v = m.group(2).strip()
        metadata[k] = v
        
    # Extract key assertions/claims (bullet points or numbered points)
    bullet_matches = re.finditer(r"^[-\*]\s+(.+)$", content, re.MULTILINE)
    for m in bullet_matches:
        text = m.group(1).strip()
        # Detect epistemic lane markers if present (e.g. [D], [IL], [S])
        lane = "unknown"
        if "[D]" in text:
            lane = "D"
            text = text.replace("[D]", "").strip()
        elif "[IL]" in text:
            lane = "IL"
            text = text.replace("[IL]", "").strip()
        elif "[S]" in text:
            lane = "S"
            text = text.replace("[S]", "").strip()
            
        claims.append({
            "text": text,
            "lane": lane
        })
        
    return metadata, claims

def compile_file(input_path, output_path):
    """
    Compiles a human-readable markdown file into a token-optimized compressed JSON packet.
    """
    if not os.path.exists(input_path):
        raise FileNotFoundError(f"Input file not found: {input_path}")
        
    with open(input_path, "r", encoding="utf-8") as f:
        original_content = f.read()
        
    metadata, claims = parse_markdown(original_content)
    
    # Compress the raw text body using gzip
    compressed_body_bytes = gzip.compress(original_content.encode("utf-8"))
    compressed_body_b64 = base64.b64encode(compressed_body_bytes).decode("utf-8")
    
    # Construct the Dense Symbolic Packet (DSP)
    dsp = {
        "metadata": metadata,
        "claims": claims,
        "compressed_body": compressed_body_b64,
        "stats": {
            "original_char_count": len(original_content),
            "compressed_char_count": len(compressed_body_b64),
            "compression_ratio": len(compressed_body_b64) / len(original_content) if len(original_content) > 0 else 0
        }
    }
    
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(dsp, f, indent=2)
        
    return dsp

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 3:
        print("Usage: python3 memory_compiler.py <input_file> <output_file>")
        sys.exit(1)
    compile_file(sys.argv[1], sys.argv[2])
