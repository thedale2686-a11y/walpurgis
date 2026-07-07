import os
import json
import sys
from memory_compiler import compile_file
from memory_decompiler import decompress_file

# Setup sandbox directories relative to this script
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INPUT_DIR = os.path.join(BASE_DIR, "input")
COMPRESSED_DIR = os.path.join(BASE_DIR, "compressed")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")

def run_tests():
    print("=== STARTING MEMORY SANDBOX VALIDATION ===")
    test_files = [f for f in os.listdir(INPUT_DIR) if f.endswith(".md")]
    
    if not test_files:
        print("[!] No test files found in input directory")
        return
        
    for fname in test_files:
        print(f"\n[*] Testing File: {fname}")
        in_path = os.path.join(INPUT_DIR, fname)
        comp_path = os.path.join(COMPRESSED_DIR, fname.replace(".md", ".zjson"))
        out_path = os.path.join(OUTPUT_DIR, fname)
        
        # 1. Compile
        dsp = compile_file(in_path, comp_path)
        print(f"    - Original size: {dsp['stats']['original_char_count']} chars")
        print(f"    - Compressed package size: {dsp['stats']['compressed_char_count']} chars")
        
        # 2. Estimate search tokens
        # Create a search-index block containing only metadata and claims (without the compressed_body)
        search_block = {
            "metadata": dsp["metadata"],
            "claims": dsp["claims"]
        }
        search_block_str = json.dumps(search_block)
        search_size = len(search_block_str)
        token_reduction_ratio = (1 - (search_size / dsp['stats']['original_char_count'])) * 100
        
        print(f"    - Search-Index representation size: {search_size} chars")
        print(f"    - Search Pass Token Reduction: {token_reduction_ratio:.2f}%")
        
        # 3. Decompile & verify lossless reconstruction
        reconstructed_content = decompress_file(comp_path, out_path)
        
        with open(in_path, "r", encoding="utf-8") as f:
            original_content = f.read()
            
        is_identical = (original_content == reconstructed_content)
        print(f"    - Lossless Reconstruction Verify: {'SUCCESS (100% Identical)' if is_identical else 'FAILED'}")
        
        if not is_identical:
            print("    [!] MISMATCH DETECTED!")
            
    print("\n=== VALIDATION COMPLETED ===")

if __name__ == "__main__":
    run_tests()
