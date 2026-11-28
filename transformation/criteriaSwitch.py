from typing import Tuple
from transformation.custom_AST import ASTNode, FunctionDef, Switch, Label


def _has_node(node: ASTNode, cls: type) -> bool:
    if isinstance(node, cls):
        return True
    return any(_has_node(c, cls) for c in node.get_children())


def _has_switch_with_label(node: ASTNode) -> bool:
    if isinstance(node, Switch) and _has_node(node, Label):
        return True
    return any(_has_switch_with_label(c) for c in node.get_children())


def check_function_criteria(func: FunctionDef) -> Tuple[bool, int]:
    if not _has_node(func, Switch):
        return False, 1
    if _has_switch_with_label(func):
        return False, 2
    return True, 0