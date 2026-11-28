import os
import sys
import copy
import json
import time
import multiprocessing as mp
from collections import Counter
from dataclasses import dataclass
from concurrent.futures import ProcessPoolExecutor, as_completed
from typing import Dict, Any, Tuple, Callable, Optional, Set

from automata.utils import compile_to_gkat, check_equiv
from automata.parser import AstToCfgkatCompiler
from automata.CFGKAT import number_of_nodes
from transformation.custom_AST import CustomAST, FunctionDef, Seq
from transformation.criteriaSwitch import check_function_criteria
from transformation.transformSwitch import transform

sys.setrecursionlimit(10000)


@dataclass(frozen=True)
class TransformationPass:
    criteria: Callable[[Any], Tuple[bool, int]]
    transform: Callable[[Any], Any]

def verify_function_node(func_node: FunctionDef, transform_fn: Callable):
    compiler = AstToCfgkatCompiler()

    t0 = time.time()
    ast_orig = CustomAST(copy.deepcopy(func_node))
    ast_trans = transform_fn(CustomAST(copy.deepcopy(func_node)))
    time_to_make_ast = time.time() - t0

    t0 = time.time()
    ast_orig_blinded = ast_orig.blind()
    ast_trans_blinded = ast_trans.blind()
    time_to_blind = time.time() - t0

    #print("Original: ", ast_orig_blinded.to_code())
    #print("Blinded: ", ast_trans_blinded.to_code())

    t0 = time.time()
    expr1 = compiler.compile(ast_orig_blinded)
    expr2 = compiler.compile(ast_trans_blinded)
    gkat_aut1 = compile_to_gkat(expr1)
    gkat_aut2 = compile_to_gkat(expr2)
    time_to_compile = time.time() - t0

    t0 = time.time()
    equiv = check_equiv(gkat_aut1, gkat_aut2)
    time_to_verify = time.time() - t0

    return equiv, time_to_make_ast, time_to_blind, time_to_compile, time_to_verify, number_of_nodes(expr1)


def process_single_file(
    filepath: str, t_pass: TransformationPass, compdb_dir: Optional[str], expand_macros: bool
) -> Dict[str, Any]:
    filename = os.path.basename(filepath)
    res: Dict[str, Any] = {
        "file_bytes": os.path.getsize(filepath) if os.path.exists(filepath) else 0,
        "parse_error": False,
        "tot_funcs": 0,
        "criteria_fails": Counter(),
        "verified_equiv": 0,
        "verified_inequiv": 0,
        "verification_errors": [],
        "time_to_make_AST": 0.0,
        "time_to_blind": 0.0,
        "time_to_compile": 0.0,
        "time_to_verify": 0.0,
        "num_nodes": 0,
    }

    try:
        ast, parse_error = CustomAST.build_from_c(
            filepath, compdb_dir=compdb_dir, expand_macros=expand_macros
        )
        res["parse_error"] = parse_error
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
        func_name = getattr(func, "name", None) or "unknown_func"
        try:
            passed, code = t_pass.criteria(func)
        except Exception:
            passed, code = False, 1

        if not passed:
            res["criteria_fails"][code] += 1
            continue

        try:
            is_equiv, t_ast, t_blind, t_comp, t_ver, n_nodes = verify_function_node(
                func, t_pass.transform
            )

            if not is_equiv:
                print("ERROR NOT EQUIV: ", filepath)

            res["verified_equiv" if is_equiv else "verified_inequiv"] += 1
            res["time_to_make_AST"] += t_ast
            res["time_to_blind"] += t_blind
            res["time_to_compile"] += t_comp
            res["time_to_verify"] += t_ver
            res["num_nodes"] += n_nodes
        except Exception as e:
            res["verification_errors"].append((f"{filename}:{func_name}", str(e)))

    return res


def load_compiled_files(compdb_dir: Optional[str]) -> Optional[Set[str]]:
    if not compdb_dir:
        return None
    compdb_path = os.path.join(compdb_dir, "compile_commands.json")
    if not os.path.isfile(compdb_path):
        return None

    with open(compdb_path, "r") as f:
        entries = json.load(f)

    compiled: Set[str] = set()
    for entry in entries:
        raw_file = entry.get("file", "")
        if raw_file:
            if not os.path.isabs(raw_file):
                raw_file = os.path.join(entry.get("directory") or compdb_dir, raw_file)
            compiled.add(os.path.realpath(raw_file))
    return compiled


def print_summary(stats: Dict[str, Any], total_time: float):
    total_files = stats["total_files"]
    parsed_files = total_files - stats["file_parse_errors"]
    clean = stats["clean_candidates"]
    equiv = stats["equiv_count"]
    completed = equiv + stats["inequiv_count"]

    print("=" * 65, flush=True)
    print(f"Total .c files in tree:               {stats['total_discovered']}")
    if stats["uncompiled_files"] is not None:
        print(f"Files not in compile_commands.json:   {stats['uncompiled_files']}")
    print(f"Compiled source files scanned:        {total_files}")
    print(f"Files successfully parsed:            {parsed_files} ({parsed_files / total_files * 100 if total_files else 0:.1f}%)")
    print(f"Files with parse errors:              {stats['file_parse_errors']} ({stats['file_parse_errors'] / total_files * 100 if total_files else 0:.1f}%)")
    print(f"Total function definitions found:     {stats['tot_funcs']}")
    print("-" * 65)
    print("FILTERING BREAKDOWN")
    for code in sorted(stats["criteria_fails"].keys(), key=str):
        print(f"  Criterion {code}: {stats['criteria_fails'][code]:8d}")
    print("-" * 65)
    print("VERIFICATION RESULTS (Qualifying Functions)")
    print(f"Total qualifying candidates:          {clean}")
    print(f"Bisimulation Equivalent:              {equiv} ({equiv / clean * 100 if clean else 0:.2f}%)")
    print(f"Bisimulation Inequivalent:            {stats['inequiv_count']}")
    print(f"Transformation / Solver Errors:       {stats['pipeline_errors']}")
    print("-" * 65)
    print(f"Time making AST's                     {stats['time_to_make_AST']:.2f} s")
    print(f"Time to Blind:                        {stats['time_to_blind']:.2f} s")
    print(f"Time to Compile:                      {stats['time_to_compile']:.2f} s")
    print(f"Time to Verify:                       {stats['time_to_verify']:.2f} s")
    print(f"Total Execution Time:                 {total_time:.2f} s")
    print("=" * 65)
    print(f"Average Time to Make AST:             {stats['time_to_make_AST'] / completed if completed else 0:.4f} s")
    print(f"Average Time to Blind:                {stats['time_to_blind'] / completed if completed else 0:.4f} s")
    print(f"Average Time to Compile:              {stats['time_to_compile'] / completed if completed else 0:.4f} s")
    print(f"Average Time to Verify:               {stats['time_to_verify'] / completed if completed else 0:.4f} s")
    print(f"Average Number of Nodes:              {stats['num_nodes'] / completed if completed else 0:.2f}")
    print("=" * 65, flush=True)


def run(
    folder: str,
    t_pass: TransformationPass,
    compdb_dir: Optional[str] = None,
    expand_macros: bool = False,
):
    if os.path.isfile(folder):
        all_c_files = [folder]
    else:
        all_c_files = sorted(
            os.path.join(root, f)
            for root, _, files in os.walk(folder)
            if "autosetup" not in root
            for f in files
            if f.endswith(".c")
        )

    total_discovered = len(all_c_files)
    compiled_set = load_compiled_files(compdb_dir)

    if compiled_set is not None:
        c_files = [f for f in all_c_files if os.path.realpath(f) in compiled_set]
        uncompiled_files = total_discovered - len(c_files)
        print(
            f"Discovered {total_discovered} .c files in '{folder}' "
            f"({len(c_files)} in compile_commands.json, {uncompiled_files} skipped/not compiled)",
            flush=True,
        )
    else:
        c_files = all_c_files
        uncompiled_files = None
        print(f"Scanning {total_discovered} .c files in '{folder}'", flush=True)

    total_files = len(c_files)
    start_time = time.time()
    last_log_time = start_time
    last_log_cands = 0
    window_bytes = 0
    last_logged_idx = 0

    stats: Dict[str, Any] = {
        "total_discovered": total_discovered,
        "uncompiled_files": uncompiled_files,
        "total_files": total_files,
        "file_parse_errors": 0,
        "tot_funcs": 0,
        "criteria_fails": Counter(),
        "clean_candidates": 0,
        "equiv_count": 0,
        "inequiv_count": 0,
        "pipeline_errors": 0,
        "time_to_make_AST": 0.0,
        "time_to_blind": 0.0,
        "time_to_compile": 0.0,
        "time_to_verify": 0.0,
        "num_nodes": 0,
    }

    ctx = mp.get_context("spawn")
    executor = ProcessPoolExecutor(max_workers=max(1, mp.cpu_count()), mp_context=ctx)
    futures = {
        executor.submit(process_single_file, f, t_pass, compdb_dir, expand_macros): f
        for f in c_files
    }

    for idx, fut in enumerate(as_completed(futures), 1):
        filepath = futures[fut]
        try:
            res = fut.result()
        except Exception as e:
            stats["file_parse_errors"] += 1
            stats["pipeline_errors"] += 1
            print(f"[WORKER_CRASH] {filepath}: {e}", flush=True)
            continue

        if res["parse_error"]:
            stats["file_parse_errors"] += 1

        stats["tot_funcs"] += res["tot_funcs"]
        window_bytes += res["file_bytes"]
        stats["criteria_fails"].update(res["criteria_fails"])
        stats["equiv_count"] += res["verified_equiv"]
        stats["inequiv_count"] += res["verified_inequiv"]
        stats["pipeline_errors"] += len(res["verification_errors"])
        stats["time_to_make_AST"] += res["time_to_make_AST"]
        stats["time_to_blind"] += res["time_to_blind"]
        stats["time_to_compile"] += res["time_to_compile"]
        stats["time_to_verify"] += res["time_to_verify"]
        stats["num_nodes"] += res["num_nodes"]
        stats["clean_candidates"] += (
            res["verified_equiv"] + res["verified_inequiv"] + len(res["verification_errors"])
        )

        for target, err in res["verification_errors"]:
            print(f"[FAIL] {target}: {err}", flush=True)

        if idx % 50 == 0 or idx == total_files:
            now = time.time()
            win_files = idx - last_logged_idx
            print(
                f"[{idx:5d}/{total_files} | {idx / total_files * 100:5.1f}%] "
                f"Cands: {stats['clean_candidates']:4d} (+{stats['clean_candidates'] - last_log_cands:2d}) | "
                f"Equiv: {stats['equiv_count']:4d} | "
                f"BatchTime: {now - last_log_time:4.2f}s | "
                f"AvgSize: {(window_bytes / (win_files * 1024)) if win_files else 0.0:5.1f} KB",
                flush=True,
            )
            last_log_time = now
            last_log_cands = stats["clean_candidates"]
            window_bytes = 0
            last_logged_idx = idx

    print_summary(stats, time.time() - start_time)

    for p in executor._processes.values():
        p.kill()
    sys.stdout.flush()
    os._exit(0)


Goto_trycatch = TransformationPass(
    criteria=check_function_criteria,
    transform=transform,
)


if __name__ == "__main__":
    mp.set_start_method("spawn", force=True)
    if len(sys.argv) >= 2:
        target_folder = os.path.abspath(sys.argv[1])
        compdb_dir = os.path.abspath(sys.argv[2]) if len(sys.argv) >= 3 else None
        expand_macros = sys.argv[3].lower() == "true" if len(sys.argv) >= 4 else False
        run(target_folder, Goto_trycatch, compdb_dir=compdb_dir, expand_macros=expand_macros)
    else:
        print("Usage: python test_transformation.py <folder_path> [compdb_dir] [expand_macros]")