from typing import Optional, Set
from transformationCLANG.custom_AST import (
    CustomAST, ASTNode, FunctionDef, Seq, Goto, Label, 
    TryCatch, CatchClause, Throw
)

def find_next_goto(node: ASTNode, seen_gotos: Optional[Set[str]] = None) -> Optional[Goto]:
    """Finds the first Goto node in depth-first order whose target hasn't been processed yet."""
    if isinstance(node, Goto):
        if seen_gotos is None or node.target not in seen_gotos:
            return node
    for child in node.get_children():
        res = find_next_goto(child, seen_gotos)
        if res:
            return res
    return None


def add_tries_and_catches_func(func: FunctionDef):
    """
    Transforms matching forward gotos and labels inside func.body into nested TryCatch nodes.
    """
    if not isinstance(func.body, Seq):
        return

    seen_gotos: Set[str] = set()
    active_seq: Seq = func.body

    while True:
        target_goto = find_next_goto(active_seq, seen_gotos)
        if not target_goto:
            break

        goto_target = target_goto.target
        seen_gotos.add(goto_target)

        # 1. Find the index in active_seq that contains target_goto
        idx_left = -1
        for i, stmt in enumerate(active_seq.statements):
            # Check if this top-level statement is or contains target_goto
            if stmt is target_goto or find_next_goto(stmt) == target_goto or goto_target in [g.target for g in _all_gotos(stmt)]:
                idx_left = i
                break

        # 2. Find the matching top-level Label in active_seq
        idx_right = -1
        label_node: Optional[Label] = None
        for i, stmt in enumerate(active_seq.statements):
            if isinstance(stmt, Label) and stmt.name == goto_target:
                idx_right = i
                label_node = stmt
                break

        if idx_left == -1 or idx_right == -1 or idx_left >= idx_right:
            continue

        # 3. Build the try block: statements from idx_left to idx_right + ghost throw
        try_stmts = list(active_seq.statements[idx_left:idx_right])
        try_stmts.append(Throw(exception_expr="", line=0))
        try_body = Seq(statements=try_stmts)

        # 4. Build the catch block: body of the label + subsequent statements in active_seq
        catch_stmts = []
        if label_node and label_node.body:
            if isinstance(label_node.body, Seq):
                catch_stmts.extend(label_node.body.statements)
            else:
                catch_stmts.append(label_node.body)

        # Any statements following the label go into the catch block
        catch_stmts.extend(active_seq.statements[idx_right + 1:])
        catch_body = Seq(statements=catch_stmts)

        # 5. Assemble the TryCatch node
        try_catch_node = TryCatch(
            try_body=try_body,
            catches=[CatchClause(exception_type="...", var_name=None, body=catch_body)]
        )

        # 6. Splice the TryCatch back into active_seq:
        # Keep everything before idx_left, replace everything after with try_catch_node
        active_seq.statements = active_seq.statements[:idx_left] + [try_catch_node]

        # For multiple nested gotos (e.g. err1, err2), next iteration nests inside the try_body
        active_seq = try_body


def _all_gotos(node: ASTNode):
    gotos = []
    if isinstance(node, Goto):
        gotos.append(node)
    for c in node.get_children():
        gotos.extend(_all_gotos(c))
    return gotos


def replace_gotos_with_throws(node: ASTNode) -> ASTNode:
    """Recursively converts all Goto nodes into Throw nodes across any AST construct."""
    if isinstance(node, Goto):
        return Throw(exception_expr="", line=getattr(node, "line", 0))

    # Recursively traverse all fields and lists on the node
    for attr, val in list(node.__dict__.items()):
        if isinstance(val, ASTNode):
            setattr(node, attr, replace_gotos_with_throws(val))
        elif isinstance(val, list):
            new_list = []
            for item in val:
                if isinstance(item, ASTNode):
                    new_list.append(replace_gotos_with_throws(item))
                else:
                    new_list.append(item)
            setattr(node, attr, new_list)

    return node


def transform(ast: CustomAST) -> CustomAST:
    """
    Step 1: Wraps qualifying goto-label segments in TryCatch nodes.
    Step 2: Replaces all Goto nodes with Throw nodes.
    """
    if not ast.root:
        return ast

    # Process all functions
    funcs = [n for n in ast.root.get_children() if isinstance(n, FunctionDef)]
    if not funcs and isinstance(ast.root, FunctionDef):
        funcs = [ast.root]

    for func in funcs:
        add_tries_and_catches_func(func)

    replace_gotos_with_throws(ast.root)
    return ast