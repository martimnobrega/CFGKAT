import copy
from typing import List, Optional, Tuple
from transformation.custom_AST import CustomAST, ASTNode, Seq, Switch, If, Break, While


def _has_switch_break(node: ASTNode) -> bool:
    if isinstance(node, (Switch, While)):
        return False
    if isinstance(node, Break):
        return True
    return any(_has_switch_break(c) for c in node.get_children())


def _flatten_seqs(stmts: List[ASTNode]) -> List[ASTNode]:
    flat: List[ASTNode] = []
    for s in stmts:
        if isinstance(s, Seq):
            flat.extend(_flatten_seqs(s.statements))
        else:
            flat.append(s)
    return flat


def _push_continuations(stmts: List[ASTNode], continuation: List[ASTNode]) -> List[ASTNode]:
    stmts = _flatten_seqs(stmts)
    out: List[ASTNode] = []

    for idx, s in enumerate(stmts):
        if isinstance(s, Break):
            return out

        if isinstance(s, If) and _has_switch_break(s):
            rest = stmts[idx + 1:] + continuation

            then_stmts = _flatten_seqs(
                list(s.then_branch.statements)
                if isinstance(s.then_branch, Seq)
                else ([s.then_branch] if s.then_branch else [])
            )
            else_stmts = _flatten_seqs(
                list(s.else_branch.statements)
                if isinstance(s.else_branch, Seq)
                else ([s.else_branch] if s.else_branch else [])
            )

            new_then = _push_continuations(then_stmts, copy.deepcopy(rest))
            new_else = _push_continuations(else_stmts, copy.deepcopy(rest))

            out.append(
                If(
                    guard=s.guard,
                    then_branch=Seq(statements=new_then),
                    else_branch=Seq(statements=new_else),
                )
            )
            return out

        out.append(copy.deepcopy(s))

    if continuation:
        out.extend(_push_continuations(continuation, []))
    return out


def lower_switch(sw: Switch) -> ASTNode:
    case_list: List[Tuple[str, List[ASTNode]]] = []
    default_stmts: List[ASTNode] = []

    for c in sw.cases:
        raw_stmts = list(c.body.statements) if isinstance(c.body, Seq) else ([c.body] if c.body else [])
        stmts = _flatten_seqs(raw_stmts)
        if c.value is None:
            default_stmts = stmts
        else:
            case_list.append((c.value, stmts))

    clean_default: List[ASTNode] = []
    for s in default_stmts:
        if isinstance(s, Break):
            break
        clean_default.append(s)

    resolved_default = _push_continuations(clean_default, [])
    else_branch: Optional[ASTNode] = Seq(statements=resolved_default)

    for i in range(len(case_list) - 1, -1, -1):
        val_i, _ = case_list[i]
        suffix: List[ASTNode] = []
        found_break = False

        for j in range(i, len(case_list)):
            for s in case_list[j][1]:
                if isinstance(s, Break):
                    found_break = True
                    break
                suffix.append(copy.deepcopy(s))
            if found_break:
                break

        if not found_break:
            suffix.extend(copy.deepcopy(clean_default))

        resolved_suffix = _push_continuations(suffix, [])
        else_branch = If(
            guard=f"({sw.condition} == {val_i})",
            then_branch=Seq(statements=resolved_suffix),
            else_branch=else_branch,
        )

    return else_branch if else_branch is not None else Seq(statements=[])


def _transform_node(node: ASTNode) -> ASTNode:
    for attr, val in list(node.__dict__.items()):
        if isinstance(val, ASTNode):
            setattr(node, attr, _transform_node(val))
        elif isinstance(val, list):
            setattr(
                node,
                attr,
                [_transform_node(x) if isinstance(x, ASTNode) else x for x in val],
            )
    if isinstance(node, Switch):
        return lower_switch(node)

    return node


def transform(ast: CustomAST) -> CustomAST:
    if not ast.root:
        return ast
    ast.root = _transform_node(ast.root)
    return ast