import os
import sys
import copy
import time
from dataclasses import dataclass
from multiprocessing import Pool, cpu_count
from typing import Dict, Any, Tuple, Callable, Optional

from automata.utils import compile_to_gkat, check_equiv
from automata.parser import AstToCfgkatCompiler
from transformation.custom_AST import CustomAST, FunctionDef, Seq
from transformation.criteria import check_function_criteria
from transformation.transform import transform
from automata.CFGKAT import number_of_nodes

sys.setrecursionlimit(10000)

@dataclass(frozen=True)
class TransformationPass:
    criteria: Callable[[Any], Tuple[bool, int]]
    transform: Callable[[Any], Any]

def verify_function_node(func_node: FunctionDef, transform_fn: Callable) -> bool:
    compiler = AstToCfgkatCompiler()

    start_time = time.time()
    ast_orig = CustomAST(copy.deepcopy(func_node))
    ast_trans = transform_fn(CustomAST(copy.deepcopy(func_node)))
    end_time = time.time()
    time_to_make_AST = (end_time - start_time)

    #print(f"Original AST: {ast_orig.to_code()}")
    #print(f"Transformed AST: {ast_trans.to_code()}")

    start_time = time.time()
    ast_orig_blinded = ast_orig.blind()
    ast_trans_blinded = ast_trans.blind()
    end_time = time.time()
    time_to_blind = (end_time - start_time)

    #print(f"Original blinded AST: {ast_orig_blinded.to_code()}")
    #print(f"Transformed blinded AST: {ast_trans_blinded.to_code()}")

    start_time = time.time()
    expr1 = compiler.compile(ast_orig_blinded)
    expr2 = compiler.compile(ast_trans_blinded)

    #print(f"Original Expression: {expr1}")
    #print(f"Transformed Expression: {expr2}")

    gkat_aut1 = compile_to_gkat(expr1)
    gkat_aut2 = compile_to_gkat(expr2)
    end_time = time.time()
    time_to_compile = (end_time - start_time)

    start_time = time.time()
    equiv = check_equiv(gkat_aut1, gkat_aut2)
    end_time = time.time()
    time_to_verify = (end_time - start_time)

    n_node = number_of_nodes(expr1)
    #print(n_node)

    return equiv, time_to_make_AST, time_to_blind, time_to_compile, time_to_verify, n_node

def process_single_file(args: Tuple[str, TransformationPass, Optional[str], bool]) -> Dict[str, Any]:
    filepath, t_pass, compdb_dir, expand_macros = args
    filename = os.path.basename(filepath)
    file_bytes = os.path.getsize(filepath) if os.path.exists(filepath) else 0

    res = {
        "file": filename,
        "file_bytes": file_bytes,
        "parse_error": False,
        "tot_funcs": 0,
        "criteria_fails": {},
        "verified_equiv": 0,
        "verified_inequiv": 0,
        "verification_errors": [],
        "time_to_make_AST": 0,
        "time_to_blind": 0,
        "time_to_compile": 0,
        "time_to_verify": 0,
        "num_nodes": 0
    }

    try:
        ast, parse_error = CustomAST.build_from_c(filepath, compdb_dir=compdb_dir, expand_macros=expand_macros)
        res["parse_error"] = parse_error
    except Exception as e:
        res["parse_error"] = True
        res["verification_errors"].append((f"{filename}:file_parse", str(e)))
        return res

    if not ast or not ast.root:
        return res

    stmts = ast.root.statements if isinstance(ast.root, Seq) else [ast.root]
    #print(stmts)

    funcs = [
        s for s in stmts 
        if isinstance(s, FunctionDef) 
        and getattr(s, "body", None) is not None
        and (bool(s.body.statements) if isinstance(s.body, Seq) else True)
    ]
    res["tot_funcs"] = len(funcs)

    for func in funcs:
        # Check time for each function
        start_time = time.time()
        func_name = getattr(func, "name", "unknown_func") or "unknown_func"

        try:
            passed, code = t_pass.criteria(func)
        except Exception:
            passed, code = False, 1

        if not passed:
            res["criteria_fails"][code] = res["criteria_fails"].get(code, 0) + 1
            continue

        try:
            is_equiv, time_to_make_AST, time_to_blind, time_to_compile, time_to_verify, num_nodes = verify_function_node(func, t_pass.transform)
            if is_equiv:
                res["verified_equiv"] += 1
            else:
                res["verified_inequiv"] += 1
            res["time_to_make_AST"] += time_to_make_AST
            res["time_to_blind"] += time_to_blind
            res["time_to_compile"] += time_to_compile
            res["time_to_verify"] += time_to_verify
            res["num_nodes"] += num_nodes
        except Exception as e:
            res["verification_errors"].append((f"{filename}:{func_name}", str(e)))
        end_time = time.time()
        if end_time - start_time > 20:
            print(f"[WARNING] Function {func_name} in file {filename} took {end_time - start_time:.2f} seconds")

    return res

def run(folder: str, t_pass: TransformationPass, compdb_dir: Optional[str] = None, expand_macros: bool = False):
    c_files = []
    if os.path.isfile(folder):
        print(f"Processing single file: {folder}")
        c_files.append(folder)

    elif os.path.isdir(folder):
        for root, _, files in os.walk(folder):
            if "autosetup" in root:
                continue
            for f in files:
                if f.endswith(".c"):
                    c_files.append(os.path.join(root, f))

    c_files.sort()
    total_files = len(c_files)

    print(f"Scanning {total_files} .c files in '{folder}'")

    num_workers = max(1, cpu_count(), 2)
    start_time = time.time()

    last_log_time = start_time
    last_log_cands = 0
    window_bytes = 0

    tot_functions = 0
    clean_candidates = 0
    criteria_fails = {}
    file_parse_errors = 0
    equiv_count = 0
    inequiv_count = 0
    pipeline_errors = 0
    time_to_make_AST = 0
    time_to_blind = 0
    time_to_compile = 0
    time_to_verify = 0
    num_nodes = 0

    worker_args = [(f, t_pass, compdb_dir, expand_macros) for f in c_files]

    with Pool(processes=num_workers, maxtasksperchild=100) as pool:
        for idx, res in enumerate(pool.imap_unordered(process_single_file, worker_args, chunksize=1), 1):
            if res["parse_error"]:
                file_parse_errors += 1

            tot_functions += res["tot_funcs"]
            window_bytes += res.get("file_bytes", 0)

            for k, count in res["criteria_fails"].items():
                criteria_fails[k] = criteria_fails.get(k, 0) + count

            equiv_count += res["verified_equiv"]
            time_to_make_AST += res["time_to_make_AST"]
            time_to_blind += res["time_to_blind"]
            time_to_compile += res["time_to_compile"]
            time_to_verify += res["time_to_verify"]
            num_nodes += res["num_nodes"]
            inequiv_count += res["verified_inequiv"]
            pipeline_errors += len(res["verification_errors"])
            clean_candidates += (res["verified_equiv"] + res["verified_inequiv"] + len(res["verification_errors"]))

            for target, err in res["verification_errors"]:
                print(f"[FAIL] {target}: {err}")

            #if idx > 100:
            #    print(f"[INFO] Processing file {idx}: {c_files[idx-1]}")

            if idx % 50 == 0 or idx == total_files:
                now = time.time()
                pct = (idx / total_files) * 100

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

    print("=" * 65)
    print(f"Source files scanned:                 {total_files}")
    parsed_files = total_files - file_parse_errors
    print(f"Files successfully parsed:            {parsed_files} ({(parsed_files / total_files * 100) if total_files else 0:.1f}%)")
    print(f"Files with parse errors:              {file_parse_errors} ({(file_parse_errors / total_files * 100) if total_files else 0:.1f}%)")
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
    print(f"Time making AST's                     {time_to_make_AST:.2f} s")
    print(f"Time to Blind:                        {time_to_blind:.2f} s")
    print(f"Time to Compile:                      {time_to_compile:.2f} s")
    print(f"Time to Verify:                       {time_to_verify:.2f} s")
    print(f"Total Execution Time:                 {total_time:.2f} s")
    print("=" * 65)
    print(f"Average Time to Make AST:             {time_to_make_AST / clean_candidates if clean_candidates > 0 else 0:.2f} s")
    print(f"Average Time to Blind:                {time_to_blind / clean_candidates if clean_candidates > 0 else 0:.2f} s")
    print(f"Average Time to Compile:              {time_to_compile / clean_candidates if clean_candidates > 0 else 0:.2f} s")
    print(f"Average Time to Verify:               {time_to_verify / clean_candidates if clean_candidates > 0 else 0:.2f} s")
    print(f"Average Number of Nodes:              {num_nodes / clean_candidates if clean_candidates > 0 else 0:.2f}")
    print("=" * 65)

Goto_trycatch = TransformationPass(
    criteria=check_function_criteria,
    transform=transform,
)

if __name__ == "__main__":
    if len(sys.argv) >= 2:
        target_folder = os.path.abspath(sys.argv[1])
        compdb_dir = os.path.abspath(sys.argv[2]) if len(sys.argv) >= 3 else None
        expand_macros = sys.argv[3].lower() == "true" if len(sys.argv) >= 4 else False
        run(target_folder, Goto_trycatch, compdb_dir=compdb_dir, expand_macros=expand_macros)
    else:
        print("Usage: python test_transformation.py <folder_path> [compdb_dir] [expand_macros]")