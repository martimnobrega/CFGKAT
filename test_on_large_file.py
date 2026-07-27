from transformation.my_ast import MyAst
from transformation.transform import transform
from time import time
import tracemalloc 
import sys
sys.setrecursionlimit(50000)


#Creates synthetic code file and tests the transformation on it, measuring time and memory usage
def generate_single_massive_function_string(num_blocks):
    lines = []
    lines.append("int main() {")
    for step in range(1, num_blocks + 1):
        lines.append(f"    if (cond_{step}) {{")
        lines.append(f"        goto err_cleanup_{step};")
        lines.append("     }")
        lines.append("")
    lines.append("    return 0;")
    for step in range(num_blocks, 0, -1):
        lines.append(f"err_cleanup_{step}:")
        lines.append(f"    cleanup_{step}();")
        
    lines.append("    return 0;")
    lines.append("}")
    
    return "\n".join(lines)


if __name__ == "__main__":
    test_sizes = [10, 25, 50, 75, 100, 200, 400, 600, 800, 1000, 1500] 
    
    print(f"{'Number of goto statements':<22}{'Number of lines':<18}{'Time (seconds)':<18}{'Peak Memory (MB)':<16}")
    print("-" * 56)
    
    for blocks in test_sizes:
        code_string = generate_single_massive_function_string(blocks)
        #number of lines in the code_string
        num_lines = len(code_string.splitlines())
        ast = MyAst()
        ast.build_from_c_code(code_string)

        tracemalloc.start()
        start_time = time()
        transform(ast)
        end_time = time()
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        peak_mb = peak / (1024 * 1024)
        elapsed_time = end_time - start_time
        
        print(f"{blocks:<22}{num_lines:<18}{elapsed_time:<18.4f}{peak_mb:<16.4f}")