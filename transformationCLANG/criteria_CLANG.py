from typing import List, Dict, Any, Tuple
from transformationCLANG.custom_AST import (
    CustomAST, ASTNode, FunctionDef, Seq, Goto, Label
)

def get_labels_gotos(node: ASTNode, depth: int = 0, cur_path: List[ASTNode] = None) -> List[Dict[str, Any]]:
    if cur_path is None:
        cur_path = []

    sequence = []

    if isinstance(node, Label):
        sequence.append({
            "type": "label",
            "name": node.name,
            "depth": depth,
            "path": cur_path,
            "node": node
        })
    elif isinstance(node, Goto):
        sequence.append({
            "type": "goto",
            "target": node.target,
            "depth": depth,
            "path": cur_path,
            "node": node
        })

    for child in node.get_children():
        sequence.extend(get_labels_gotos(child, depth + 1, cur_path + [node]))

    return sequence


def check_function_criteria(func: FunctionDef, debug: bool = False) -> Tuple[bool, int]:
    """
    Checks if a single function meets the 5 criteria for try-catch rewriting.
    """
    if not isinstance(func.body, Seq):
        if debug:
            print(f"[{func.name}] Body is not a Seq node")
        return False, 2

    sequence = get_labels_gotos(func)
    for i, s in enumerate(sequence):
        s["index"] = i

    gotos = [s for s in sequence if s["type"] == "goto"]
    labels = [s for s in sequence if s["type"] == "label"]

    # Criteria 1: Must contain both gotos and labels
    if not gotos or not labels:
        if debug:
            print(f"[{func.name}] Criteria 1 failed: Missing gotos ({len(gotos)}) or labels ({len(labels)})")
        return False, 1

    # Criteria 2: ALL labels in the function must reside strictly at the top level of func.body
    if not isinstance(func.body, Seq):
        return False, 2

    top_level_label_ids = {id(s) for s in func.body.statements if isinstance(s, Label)}
    all_label_ids = {id(lbl["node"]) for lbl in labels}

    if top_level_label_ids != all_label_ids:
        if debug:
            nested_names = [lbl["name"] for lbl in labels if id(lbl["node"]) not in top_level_label_ids]
            print(f"[{func.name}] Criteria 2 failed: Labels {nested_names} are nested inside sub-blocks, not top-level body")
        return False, 2

    # Criteria 3: Consecutive distinct goto targets must match reversed label declaration order
    goto_order = []
    for g in gotos:
        target = g["target"]
        if not goto_order or target != goto_order[-1]:
            goto_order.append(target)

    label_order = [lbl["name"] for lbl in labels]
    expected_order = list(reversed(label_order))
    if goto_order != expected_order:
        if debug:
            print(f"[{func.name}] Criteria 3 failed: Goto sequence {goto_order} != reversed labels {expected_order}")
        return False, 3

    # Criteria 4: Only common ancestor allowed between gotos to different labels is the function body Seq
    for i in range(len(gotos)):
        for j in range(i + 1, len(gotos)):
            g_i = gotos[i]
            g_j = gotos[j]
            if g_i["target"] != g_j["target"]:
                common = [node for node in g_i["path"] if node in g_j["path"]]
                illegal = [node for node in common if node is not func and node is not func.body]

                if illegal:
                    if debug:
                        bad_type = type(illegal[-1]).__name__
                        print(f"[{func.name}] Criteria 4 failed: Gotos '{g_i['target']}' & '{g_j['target']}' share illegal ancestor '{bad_type}'")
                    return False, 4

    # Criteria 5: All gotos must appear BEFORE the first cleanup label (pure forward jumps)
    last_goto_idx = max(g["index"] for g in gotos)
    first_label_idx = min(l["index"] for l in labels)
    if last_goto_idx > first_label_idx:
        if debug:
            print(f"[{func.name}] Criteria 5 failed: Last goto (idx {last_goto_idx}) is after first label (idx {first_label_idx})")
        return False, 5

    if debug:
        print(f"[{func.name}] All criteria met successfully!")
    return True, 0


def check_criteria(ast: CustomAST, debug: bool = False) -> Tuple[bool, int]:
    """
    Scans functions in the CustomAST. Returns (True, 0) if at least one function
    qualifies and none of the targeted functions fail mid-structure.
    """
    if not ast.root:
        return False, 1

    funcs = [n for n in ast.root.get_children() if isinstance(n, FunctionDef)]
    if not funcs and isinstance(ast.root, FunctionDef):
        funcs = [ast.root]

    results = []
    for f in funcs:
        res, code = check_function_criteria(f, debug=debug)
        results.append((res, code))

    candidates = [r for r in results if r[0]]
    if candidates:
        return True, 0

    failures = [code for res, code in results if code != 1]
    return False, (failures[0] if failures else 1)