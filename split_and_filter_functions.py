#!/usr/bin/env python3
import os
import sys

# Increase recursion limit for deep ASTs
sys.setrecursionlimit(10000)

from transformationCLANG.custom_AST import CustomAST, FunctionDef, Seq, ASTNode
from transformationCLANG.criteria_CLANG import check_function_criteria

# Statistics Counters
TOT_FUNCTIONS = 0
CLEAN_FUNCTIONS = 0

CRITERIA_1_FAIL = 0  # Missing gotos or labels
CRITERIA_2_FAIL = 0  # Labels not at top-level body
CRITERIA_3_FAIL = 0  # Goto order != reversed label order
CRITERIA_4_FAIL = 0  # Gotos share illegal common ancestor
CRITERIA_5_FAIL = 0  # Gotos appear after first label (backward/intermixed jump)
OTHER_FAIL_COUNT = 0 # AST build / parse / write errors


def format_ast_to_c(node: ASTNode, indent: int = 0) -> str:
    """Fallback C emitter if CustomAST does not have to_code()."""
    ind = "    " * indent
    if isinstance(node, FunctionDef):
        body_str = format_ast_to_c(node.body, indent + 1)
        params_str = ", ".join(node.params) if hasattr(node, "params") and node.params else "void"
        ret_type = getattr(node, "return_type", "int") or "int"
        return f"{ret_type} {node.name}({params_str}) {{\n{body_str}\n}}\n"
    elif isinstance(node, Seq):
        lines = []
        for s in node.statements:
            res = format_ast_to_c(s, indent)
            if res.strip():
                lines.append(res)
        return "\n".join(lines)
    else:
        raw = getattr(node, "raw_code", None) or getattr(node, "expr", None) or str(node)
        raw = raw.strip()
        if raw and not raw.endswith(";") and not raw.endswith(":"):
            raw += ";"
        return f"{ind}{raw}"


def process_function(func_node: FunctionDef, output_folder: str, file_name: str, debug: bool = False):
    global TOT_FUNCTIONS, CLEAN_FUNCTIONS
    global CRITERIA_1_FAIL, CRITERIA_2_FAIL, CRITERIA_3_FAIL, CRITERIA_4_FAIL, CRITERIA_5_FAIL, OTHER_FAIL_COUNT

    TOT_FUNCTIONS += 1
    func_name = func_node.name or "unknown_func"

    # Evaluate the 5 criteria using transformationCLANG.criteria
    try:
        passed, code = check_function_criteria(func_node, debug=debug)
    except Exception as e:
        OTHER_FAIL_COUNT += 1
        if debug:
            print(f"[{func_name}] Error during criteria check: {e}")
        return

    if not passed:
        if code == 1:
            CRITERIA_1_FAIL += 1
        elif code == 2:
            CRITERIA_2_FAIL += 1
        elif code == 3:
            CRITERIA_3_FAIL += 1
        elif code == 4:
            CRITERIA_4_FAIL += 1
        elif code == 5:
            CRITERIA_5_FAIL += 1
        else:
            OTHER_FAIL_COUNT += 1
        return

    # Check for empty body
    if not func_node.body or (isinstance(func_node.body, Seq) and not func_node.body.statements):
        OTHER_FAIL_COUNT += 1
        return

    # Write qualifying function to file
    out_file = os.path.join(output_folder, f"{file_name}_{func_name}.c")
    try:
        func_ast = CustomAST(func_node)
        if hasattr(func_ast, "to_code") and callable(func_ast.to_code):
            content = func_ast.to_code()
        elif hasattr(func_node, "to_code") and callable(func_node.to_code):
            content = func_node.to_code()
        else:
            content = format_ast_to_c(func_node)

        with open(out_file, "w", encoding="utf-8") as f:
            f.write(content)

        # RE-VALIDATION GUARD:
        # Ensure the serialized C code re-parses with identical criteria validity!
        try:
            re_ast = CustomAST.build_from_c(out_file)
            re_funcs = [n for n in re_ast.root.get_children() if isinstance(n, FunctionDef)]
            if not re_funcs and isinstance(re_ast.root, FunctionDef):
                re_funcs = [re_ast.root]

            if not re_funcs or not check_function_criteria(re_funcs[0], debug=False)[0]:
                os.remove(out_file)
                CRITERIA_2_FAIL += 1
                return
        except Exception:
            if os.path.exists(out_file):
                os.remove(out_file)
            OTHER_FAIL_COUNT += 1
            return

        CLEAN_FUNCTIONS += 1
        if debug:
            print(f"Successfully extracted: {out_file}")
    except Exception as e:
        OTHER_FAIL_COUNT += 1
        if debug:
            print(f"[{func_name}] Failed to serialize/write: {e}")


def process_file_ast(ast: CustomAST, output_folder: str, file_name: str, debug: bool = False):
    """Walks the AST root and checks every top-level FunctionDef."""
    if not ast or not ast.root:
        return

    stmts = ast.root.statements if isinstance(ast.root, Seq) else [ast.root]
    for stmt in stmts:
        if isinstance(stmt, FunctionDef):
            process_function(stmt, output_folder, file_name, debug=debug)


def process_folder(path: str, output_folder: str, debug: bool = False):
    global OTHER_FAIL_COUNT

    c_files = []
    for root, _, files in os.walk(path):
        for file in files:
            if file.endswith(".c"):
                c_files.append(os.path.join(root, file))

    n_files = len(c_files)
    print(f"Found {n_files} .c files in folder '{path}'\n")

    for i, c_file in enumerate(c_files, 1):
        file_base = os.path.splitext(os.path.basename(c_file))[0]
        try:
            ast = CustomAST.build_from_c(c_file)
            process_file_ast(ast, output_folder, file_base, debug=debug)
        except Exception as e:
            OTHER_FAIL_COUNT += 1
            if debug:
                print(f"Clang parse error in {c_file}: {e}")

        # Live telemetry every 50 files or on the final file
        if i % 50 == 0 or i == n_files:
            pct = (i / n_files) * 100
            print(
                f"[{i:5d}/{n_files} | {pct:5.1f}%] "
                f"Total Funcs: {TOT_FUNCTIONS:5d} | "
                f"Clean Passed: {CLEAN_FUNCTIONS:4d} | "
                f"Parse/Other Issues: {OTHER_FAIL_COUNT:4d}"
            )


if __name__ == "__main__":
    if len(sys.argv) >= 3:
        folder_path = sys.argv[1]
        out_folder = sys.argv[2]
        debug_flag = "--debug" in sys.argv

        os.makedirs(out_folder, exist_ok=True)
        process_folder(folder_path, out_folder, debug=debug_flag)

        print("\n" + "=" * 65)
        print("EXTRACTION SUMMARY")
        print("=" * 65)
        print(f"Total functions processed:            {TOT_FUNCTIONS}")
        print(f"Clean functions passing all criteria: {CLEAN_FUNCTIONS}")
        print("-" * 65)
        print(f"Criteria 1 (No gotos or labels):      {CRITERIA_1_FAIL}")
        print(f"Criteria 2 (Label not top-level):     {CRITERIA_2_FAIL}")
        print(f"Criteria 3 (Goto/label order mismatch):{CRITERIA_3_FAIL}")
        print(f"Criteria 4 (Illegal common ancestor): {CRITERIA_4_FAIL}")
        print(f"Criteria 5 (Goto after first label):  {CRITERIA_5_FAIL}")
        print(f"Other / parse issues:                 {OTHER_FAIL_COUNT}")
        print("=" * 65)
    else:
        print("Usage: python split_and_filter_functions.py <input_folder> <output_folder> [--debug]")