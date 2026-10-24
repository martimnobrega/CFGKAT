import os
import sys
import copy
import time
from multiprocessing import Pool, cpu_count
from typing import Dict, Any, List

from automata.utils import compile_to_gkat, check_equiv
from automata.parser import AstToCfgkatCompiler
from transformationCLANG.custom_AST import CustomAST, FunctionDef, Seq
from transformationCLANG.criteria_CLANG import check_function_criteria
from transformationCLANG.transform_CLANG import transform

sys.setrecursionlimit(10000)


def verify_function_node(func_node: FunctionDef) -> tuple:
    compiler = AstToCfgkatCompiler()

    ast_orig = CustomAST(copy.deepcopy(func_node))
    ast_trans = transform(CustomAST(copy.deepcopy(func_node)))

    ast_orig_blinded = ast_orig.blind()
    ast_trans_blinded = ast_trans.blind()

    expr1 = compiler.compile(ast_orig_blinded)
    expr2 = compiler.compile(ast_trans_blinded)

    gkat_aut1 = compile_to_gkat(expr1)
    gkat_aut2 = compile_to_gkat(expr2)

    are_equiv = check_equiv(gkat_aut1, gkat_aut2)
    return are_equiv


def process_single_file(filepath: str) -> Dict[str, Any]:
    filename = os.path.basename(filepath)
    res = {
        "file": filename,
        "parse_error": False,
        "tot_funcs": 0,
        "criteria_fails": {1: 0, 2: 0, 3: 0, 4: 0, 5: 0},
        "verified_equiv": 0,
        "verified_inequiv": 0,
        "verification_errors": [],
    }

    if os.path.getsize(filepath) > 500 * 1024:
        res["verification_errors"].append((filename, "Skipped: file exceeds 500KB cap"))
        return res

    try:
        ast = CustomAST.build_from_c(filepath)
    except Exception as e:
        res["parse_error"] = True
        res["verification_errors"].append((f"{filename}:file_parse", str(e)))
        return res

    if not ast or not ast.root:
        return res

    stmts = ast.root.statements if isinstance(ast.root, Seq) else [ast.root]
    funcs = [s for s in stmts if isinstance(s, FunctionDef)]
    res["tot_funcs"] = len(funcs)

    for func in funcs:
        func_name = func.name or "unknown_func"

        try:
            passed, code = check_function_criteria(func, debug=False)
        except Exception:
            passed, code = False, 1

        if not passed:
            res["criteria_fails"][code if code in res["criteria_fails"] else 1] += 1
            continue

        is_equiv = verify_function_node(func)
        if is_equiv:
            res["verified_equiv"] += 1
        else:
            res["verified_inequiv"] += 1

    return res


def run(folder: str):
    if not os.path.isdir(folder):
        print(f"Error: Directory '{folder}' does not exist.")
        sys.exit(1)

    c_files = []
    for root, _, files in os.walk(folder):
        for f in files:
            if f.endswith(".c"):
                c_files.append(os.path.join(root, f))

    c_files.sort()
    total_files = len(c_files)

    print(f"Total: {total_files} .c files")

    num_workers = max(1, min(cpu_count(), 4))
    start_time = time.time()

    tot_functions = 0
    clean_candidates = 0
    criteria_fails = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
    file_parse_errors = 0
    equiv_count = 0
    inequiv_count = 0
    pipeline_errors = 0

    with Pool(processes=num_workers, maxtasksperchild=100) as pool:
        for idx, res in enumerate(pool.imap_unordered(process_single_file, c_files, chunksize=10), 1):
            if res["parse_error"]:
                file_parse_errors += 1

            tot_functions += res["tot_funcs"]
            for k in criteria_fails:
                criteria_fails[k] += res["criteria_fails"][k]

            equiv_count += res["verified_equiv"]
            inequiv_count += res["verified_inequiv"]
            pipeline_errors += len(res["verification_errors"])
            clean_candidates += (res["verified_equiv"] + res["verified_inequiv"] + len(res["verification_errors"]))

            for target, err in res["verification_errors"]:
                print(f"[FAIL] {target}: {err}")

            if idx % 50 == 0 or idx == total_files:
                pct = (idx / total_files) * 100
                elapsed = time.time() - start_time
                rate = idx / elapsed if elapsed > 0 else 0.0
                print(
                    f"[{idx:5d}/{total_files} | {pct:5.1f}%] "
                    f"Candidates: {clean_candidates:4d} | "
                    f"Equiv: {equiv_count:4d} | "
                    f"Inequiv: {inequiv_count:2d} | "
                    f"Errors: {pipeline_errors:2d} | "
                    f"Speed: {rate:4.1f} files/s"
                )

    total_time = time.time() - start_time

    print("\n" + "=" * 65)
    print("SUMMARY")
    print("=" * 65)
    print(f"Source files scanned:                 {total_files}")
    print(f"Files failed Clang parsing:           {file_parse_errors}")
    print(f"Total function definitions found:     {tot_functions}")
    print("-" * 65)
    print("FILTERING BREAKDOWN")
    print(f"Criteria 1 (No gotos / labels):       {criteria_fails[1]}")
    print(f"Criteria 2 (Label not at body level): {criteria_fails[2]}")
    print(f"Criteria 3 (Goto/label order mismatch):{criteria_fails[3]}")
    print(f"Criteria 4 (Illegal common ancestor): {criteria_fails[4]}")
    print(f"Criteria 5 (Goto after first label):  {criteria_fails[5]}")
    print("-" * 65)
    print("VERIFICATION RESULTS (Qualifying Functions)")
    print(f"Total verified candidates:            {clean_candidates}")
    equiv_pct = (equiv_count / clean_candidates * 100) if clean_candidates > 0 else 0.0
    print(f"Bisimulation Equivalent:              {equiv_count} ({equiv_pct:.2f}%)")
    print(f"Bisimulation Inequivalent:            {inequiv_count}")
    print(f"Transformation / Solver Errors:       {pipeline_errors}")
    print("-" * 65)
    print(f"Total Execution Time:                 {total_time:.2f} s")
    if clean_candidates > 0:
        print(f"Average Time per Valid Function:      {(total_time / clean_candidates) * 1000:.2f} ms")
    print("=" * 65)


if __name__ == "__main__":
    if len(sys.argv) == 2:
        run(sys.argv[1])
    else:
        print("Usage: python test_transformation.py <folder_path>")