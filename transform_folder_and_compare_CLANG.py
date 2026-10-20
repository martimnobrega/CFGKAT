#!/usr/bin/env python3
import os
import sys
import time
from multiprocessing import Pool, cpu_count

# Increase recursion depth for deeply nested ASTs/expressions
sys.setrecursionlimit(10000)

from automata.utils import compile_to_gkat, check_equiv
from automata.parser import AstToCfgkatCompiler
from transformationCLANG.custom_AST import CustomAST
from transformationCLANG.transform_CLANG import transform


def verify_single_file(filepath: str):
    """
    Runs isolated in a worker process. When the worker finishes maxtasksperchild,
    the OS reclaims 100% of the native C memory from libclang and Z3.
    """
    filename = os.path.basename(filepath)
    try:
        compiler = AstToCfgkatCompiler()

        # 1. Build original AST and transformed AST using Clang
        ast_orig = CustomAST.build_from_c(filepath)
        ast_trans = transform(CustomAST.build_from_c(filepath))

        # 2. Blind both ASTs
        ast_orig_blinded = ast_orig.blind()
        ast_trans_blinded = ast_trans.blind()

        # 3. Compile AST to CF-GKAT
        expr1 = compiler.compile(ast_orig_blinded)
        expr2 = compiler.compile(ast_trans_blinded)

        # 4. Thompson Construction to GKAT Automata
        gkat_aut1 = compile_to_gkat(expr1)
        gkat_aut2 = compile_to_gkat(expr2)

        # 5. Bisimulation check via Z3
        are_equivalent = check_equiv(gkat_aut1, gkat_aut2)

        if are_equivalent:
            return ("equiv", filename, None)
        else:
            return ("inequiv", filename, None)

    except Exception as e:
        return ("error", filename, str(e))


def run_transform_and_compare(folder: str):
    if not os.path.isdir(folder):
        print(f"Error: Directory '{folder}' does not exist.")
        sys.exit(1)

    filenames = sorted([f for f in os.listdir(folder) if f.endswith(".c") or f.endswith(".cpp")])
    total_files = len(filenames)

    if total_files == 0:
        print(f"No .c or .cpp files found in '{folder}'.")
        return

    filepaths = [os.path.join(folder, f) for f in filenames]

    # Use available CPU cores (cap at 8 to balance memory if container RAM is limited)
    num_workers = max(1, min(cpu_count(), 8))
    print(f"Starting verification over {total_files} files using {num_workers} parallel workers...")
    print(f"Worker recycling configured: maxtasksperchild=100 (prevents OOM leaks)\n")

    trues = 0
    falses = 0
    errors = 0
    start_time = time.time()

    # maxtasksperchild=100 ensures workers exit and release all native RAM regularly
    with Pool(processes=num_workers, maxtasksperchild=100) as pool:
        for n, (status, filename, err_msg) in enumerate(pool.imap_unordered(verify_single_file, filepaths, chunksize=20), 1):
            if status == "equiv":
                trues += 1
            elif status == "inequiv":
                falses += 1
                print(f"[{n:5d}/{total_files}] Inequivalence detected: {filename}")
            else:
                errors += 1
                print(f"[{n:5d}/{total_files}] Error in {filename}: {err_msg}")

            # Telemetry update every 50 files or on the final file
            if n % 50 == 0 or n == total_files:
                pct = (n / total_files) * 100
                elapsed = time.time() - start_time
                rate = n / elapsed if elapsed > 0 else 0.0
                print(
                    f"[{n:5d}/{total_files} | {pct:5.1f}%] "
                    f"Equiv: {trues:5d} | "
                    f"Inequiv: {falses:4d} | "
                    f"Errors: {errors:4d} | "
                    f"Speed: {rate:4.1f} files/s"
                )

    total_time = time.time() - start_time
    print("\n" + "=" * 65)
    print("TRANSFORMATION & VERIFICATION SUMMARY")
    print("=" * 65)
    print(f"Total files evaluated:      {total_files}")
    print(f"Bisimulation Equivalent:    {trues} ({(trues/total_files)*100:.2f}%)")
    print(f"Bisimulation Inequivalent:  {falses}")
    print(f"Pipeline / Solver Errors:   {errors}")
    print(f"Total Execution Time:       {total_time:.2f} s")
    print(f"Average Time per File:      {(total_time/total_files)*1000:.2f} ms")
    print("=" * 65)


if __name__ == "__main__":
    if len(sys.argv) == 2:
        run_transform_and_compare(sys.argv[1])
    else:
        print("Usage: python transform_folder_and_compare_CLANG.py <folder_path>")