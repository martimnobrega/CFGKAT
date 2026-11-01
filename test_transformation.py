import os
import sys
import copy
import time
from dataclasses import dataclass
from multiprocessing import Pool, cpu_count
from typing import Dict, Any, List, Tuple, Callable

from automata.utils import compile_to_gkat, check_equiv
from automata.parser import AstToCfgkatCompiler
from transformation.custom_AST import CustomAST, FunctionDef, Seq
from transformation.criteria import check_function_criteria
from transformation.transform import transform

sys.setrecursionlimit(10000)


@dataclass(frozen=True)
class TransformationPass:
    name: str
    criteria: Callable[[Any], Tuple[bool, int]]
    transform: Callable[[Any], Any]


def verify_function_node(func_node: FunctionDef, transform_fn: Callable) -> bool:
    compiler = AstToCfgkatCompiler()

    ast_orig = CustomAST(copy.deepcopy(func_node))
    ast_trans = transform_fn(CustomAST(copy.deepcopy(func_node)))

    ast_orig_blinded = ast_orig.blind()
    ast_trans_blinded = ast_trans.blind()

    expr1 = compiler.compile(ast_orig_blinded)
    expr2 = compiler.compile(ast_trans_blinded)

    gkat_aut1 = compile_to_gkat(expr1)
    gkat_aut2 = compile_to_gkat(expr2)

    return check_equiv(gkat_aut1, gkat_aut2)


def process_single_file(args: Tuple[str, TransformationPass]) -> Dict[str, Any]:
    filepath, t_pass = args
    filename = os.path.basename(filepath)
    file_bytes = os.path.getsize(filepath) if os.path.exists(filepath) else 0

    res = {
        "file": filename,
        "file_bytes": file_bytes,
        "missing_headers": False,
        "parse_error": False,
        "tot_funcs": 0,
        "criteria_fails": {},
        "verified_equiv": 0,
        "verified_inequiv": 0,
        "verification_errors": [],
    }

    try:
        ast, flags = CustomAST.build_from_c(filepath)
        res["missing_headers"] = flags["missing_headers"]
        res["parse_error"] = flags["has_syntax_error"]
    except Exception as e:
        res["parse_error"] = True
        res["verification_errors"].append((f"{filename}:file_parse", str(e)))
        return res

    if not ast or not ast.root:
        return res

    stmts = ast.root.statements if isinstance(ast.root, Seq) else [ast.root]

    funcs = [
        s for s in stmts 
        if isinstance(s, FunctionDef) 
        and getattr(s, "body", None) is not None
        and (bool(s.body.statements) if isinstance(s.body, Seq) else True)
    ]
    res["tot_funcs"] = len(funcs)

    for func in funcs:
        func_name = getattr(func, "name", "unknown_func") or "unknown_func"

        try:
            passed, code = t_pass.criteria(func)
        except Exception:
            passed, code = False, 1

        if not passed:
            res["criteria_fails"][code] = res["criteria_fails"].get(code, 0) + 1
            continue

        try:
            is_equiv = verify_function_node(func, t_pass.transform)
            if is_equiv:
                res["verified_equiv"] += 1
            else:
                res["verified_inequiv"] += 1
        except Exception as e:
            res["verification_errors"].append((f"{filename}:{func_name}", str(e)))

    return res

def run(folder: str, t_pass: TransformationPass):
    if not os.path.isdir(folder):
        print(f"Error: Directory '{folder}' does not exist.")
        sys.exit(1)

    c_files = []
    for root, _, files in os.walk(folder):
        if "autosetup" in root:
            continue
        for f in files:
            if f.endswith(".c"):
                c_files.append(os.path.join(root, f))

    c_files.sort()
    total_files = len(c_files)

    print(f"[{t_pass.name}] Scanning {total_files} .c files in '{folder}'")

    num_workers = max(1, min(cpu_count(), 2))
    start_time = time.time()

    last_log_time = start_time
    last_log_cands = 0

    tot_functions = 0
    clean_candidates = 0
    criteria_fails = {}
    file_parse_errors = 0
    files_missing_headers = 0  # <--- Added
    equiv_count = 0
    inequiv_count = 0
    pipeline_errors = 0

    worker_args = [(f, t_pass) for f in c_files]

    last_log_time = start_time
    last_log_cands = 0
    window_bytes = 0

    with Pool(processes=num_workers, maxtasksperchild=100) as pool:
        for idx, res in enumerate(pool.imap_unordered(process_single_file, worker_args, chunksize=10), 1):
            if res["parse_error"]:
                file_parse_errors += 1

            if res.get("missing_headers", False):  # <--- Added
                files_missing_headers += 1

            tot_functions += res["tot_funcs"]
            window_bytes += res.get("file_bytes", 0)

            for k, count in res["criteria_fails"].items():
                criteria_fails[k] = criteria_fails.get(k, 0) + count

            equiv_count += res["verified_equiv"]
            inequiv_count += res["verified_inequiv"]
            pipeline_errors += len(res["verification_errors"])
            clean_candidates += (res["verified_equiv"] + res["verified_inequiv"] + len(res["verification_errors"]))

            for target, err in res["verification_errors"]:
                print(f"[FAIL] {target}: {err}")

            if idx % 50 == 0 or idx == total_files:
                now = time.time()
                pct = (idx / total_files) * 100

                # Window metrics for the 50 files
                win_time = now - last_log_time
                win_cands = clean_candidates - last_log_cands
                win_files = idx - (idx - (50 if idx % 50 == 0 else (idx % 50)))
                avg_kb = (window_bytes / (win_files * 1024)) if win_files > 0 else 0.0

                print(
                    f"[{idx:5d}/{total_files} | {pct:5.1f}%] "
                    f"Cands: {clean_candidates:4d} (+{win_cands:2d}) | "
                    f"Equiv: {equiv_count:4d} | "
                    f"BatchTime: {win_time:4.2f}s | "
                    f"AvgSize: {avg_kb:5.1f} KB"
                )

                last_log_time = now
                last_log_cands = clean_candidates
                window_bytes = 0

    total_time = time.time() - start_time

    print("\n" + "=" * 65)
    print(f"SUMMARY: {t_pass.name}")
    print("=" * 65)
    print(f"Source files scanned:                 {total_files}")
    parsed_files = total_files - file_parse_errors
    print(f"Files successfully parsed:            {parsed_files} ({(parsed_files / total_files * 100) if total_files else 0:.1f}%)")
    print(f"Files with missing headers:           {files_missing_headers} ({(files_missing_headers / total_files * 100) if total_files else 0:.1f}%)")
    print(f"Files rejected for syntax errors:     {file_parse_errors} ({(file_parse_errors / total_files * 100) if total_files else 0:.1f}%)")
    print(f"Total function definitions found:     {tot_functions}")
    print("-" * 65)
    print("FILTERING BREAKDOWN")
    for code in sorted(criteria_fails.keys()):
        print(f"  Criterion {code}: {criteria_fails[code]:8d}")
    print("-" * 65)
    print("VERIFICATION RESULTS (Qualifying Functions)")
    print(f"Total verified candidates:            {clean_candidates}")
    equiv_pct = (
        (equiv_count / clean_candidates * 100) if clean_candidates > 0 else 0.0
    )
    print(
        f"Bisimulation Equivalent:              {equiv_count} ({equiv_pct:.2f}%)"
    )
    print(f"Bisimulation Inequivalent:            {inequiv_count}")
    print(f"Transformation / Solver Errors:       {pipeline_errors}")
    print("-" * 65)
    print(f"Total Execution Time:                 {total_time:.2f} s")
    if clean_candidates > 0:
        print(
            f"Average Time per Valid Function:      {(total_time / clean_candidates) * 1000:.2f} ms"
        )
    print("=" * 65)

def default_goto_criteria(fn):
    return check_function_criteria(fn, debug=False)

DEFAULT_GOTO_PASS = TransformationPass(
    name="GotoToTryCatch",
    criteria=default_goto_criteria,
    transform=transform,
)

if __name__ == "__main__":
    if len(sys.argv) >= 2:
        target_folder = sys.argv[1]
        run(target_folder, DEFAULT_GOTO_PASS)
    else:
        print("Usage: python runner.py <folder_path>")