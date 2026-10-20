import os, re, hashlib
from dataclasses import dataclass, field
from typing import List, Optional, Tuple
import clang.cindex
from clang.cindex import CursorKind, Index, TranslationUnit

for lib in ["/usr/lib/libclang.so", "/usr/lib/llvm-14/lib/libclang.so"]:
    if os.path.exists(lib):
        clang.cindex.Config.set_library_file(lib); break

# ---------------------------------------------------------------------------
# 1. Compact AST Nodes
# ---------------------------------------------------------------------------
@dataclass
class ASTNode:
    def get_children(self) -> List["ASTNode"]:
        return []

@dataclass
class Seq(ASTNode):
    statements: List[ASTNode] = field(default_factory=list)
    def get_children(self): return self.statements

@dataclass
class FunctionDef(ASTNode):
    name: str; return_type: str; params: List[str] = field(default_factory=list); body: ASTNode = field(default_factory=Seq)
    def get_children(self): return [self.body]

@dataclass
class Action(ASTNode):
    raw_code: str; kind_name: str = "ACTION"; line: int = 0

@dataclass
class Label(ASTNode):
    name: str; body: ASTNode; line: int = 0
    def get_children(self): return [self.body]

@dataclass
class Goto(ASTNode): target: str; line: int = 0
@dataclass
class Return(ASTNode): expr: Optional[str] = None; line: int = 0
@dataclass
class Break(ASTNode): line: int = 0
@dataclass
class Continue(ASTNode): line: int = 0
@dataclass
class Throw(ASTNode): exception_expr: str; line: int = 0

@dataclass
class If(ASTNode):
    guard: str; then_branch: ASTNode; else_branch: Optional[ASTNode] = None
    def get_children(self): return [self.then_branch] + ([self.else_branch] if self.else_branch else [])

@dataclass
class While(ASTNode):
    guard: str; body: ASTNode
    def get_children(self): return [self.body]

@dataclass
class SwitchCase(ASTNode):
    value: Optional[str]; body: ASTNode
    def get_children(self): return [self.body]

@dataclass
class Switch(ASTNode):
    condition: str; cases: List[SwitchCase] = field(default_factory=list)
    def get_children(self): return self.cases

@dataclass
class CatchClause(ASTNode):
    exception_type: str; var_name: Optional[str]; body: ASTNode
    def get_children(self): return [self.body]

@dataclass
class TryCatch(ASTNode):
    try_body: ASTNode; catches: List[CatchClause] = field(default_factory=list)
    def get_children(self): return [self.try_body] + self.catches

# ---------------------------------------------------------------------------
# 2. Main CustomAST Class
# ---------------------------------------------------------------------------
class CustomAST:
    def __init__(self, root: Optional[ASTNode] = None):
        self.root = root

    @staticmethod
    def _toks(cursor) -> str:
        toks = [t.spelling for t in cursor.get_tokens()]
        if not toks: return cursor.spelling or cursor.displayname or ""
        s = " ".join(toks)
        s = re.sub(r'\s+([,;:\)\]])', r'\1', s)
        s = re.sub(r'([\(\[])\s+', r'\1', s)
        s = re.sub(r'<\s*([a-zA-Z0-9_\.]+)\s*>', r'<\1>', s)
        return re.sub(r'\s*(\+\+|--)\s*', r'\1', s)

    @classmethod
    def _convert(cls, c) -> Optional[ASTNode]:
        k, ch = c.kind, list(c.get_children())
        t = lambda idx: cls._toks(ch[idx]) if len(ch) > idx else "true"
        conv = lambda idx: cls._convert(ch[idx]) if len(ch) > idx else Seq()

        if k == CursorKind.FUNCTION_DECL:
            params = [f"{p.type.spelling} {p.spelling}".strip() for p in ch if p.kind == CursorKind.PARM_DECL]
            body = next((cls._convert(p) for p in ch if p.kind == CursorKind.COMPOUND_STMT), Seq())
            return FunctionDef(c.spelling, c.result_type.spelling, params, body)
        if k == CursorKind.COMPOUND_STMT:
            return Seq([s for s in (cls._convert(x) for x in ch) if s])
        if k == CursorKind.IF_STMT:
            return If(t(0), conv(1), cls._convert(ch[2]) if len(ch) > 2 else None)
        if k == CursorKind.WHILE_STMT:
            return While(t(0), conv(1))
        if k == CursorKind.FOR_STMT:
            body = cls._convert(ch[-1]) if ch else Seq()
            init = cls._convert(ch[0]) if len(ch) > 1 and ch[0].kind in (CursorKind.DECL_STMT, CursorKind.BINARY_OPERATOR) else None
            cond = t(1 if init else 0) if len(ch) > (2 if init else 1) else "true"
            inc = cls._convert(ch[-2]) if len(ch) > 2 else None
            loop = While(cond, Seq([body] + ([inc] if inc else [])))
            return Seq([init, loop]) if init else loop
        if k == CursorKind.DO_STMT:
            b = conv(0); return Seq([b, While(t(1), b)])
        if k == CursorKind.SWITCH_STMT:
            cases = []
            if len(ch) > 1:
                current_val = None
                current_stmts = []

                def unwrap_case_labels(node):
                    """Unwraps stacked cases like case 1: case 2:"""
                    labels = []
                    curr = node
                    while curr and curr.kind in (CursorKind.CASE_STMT, CursorKind.DEFAULT_STMT):
                        c_kids = list(curr.get_children())
                        if curr.kind == CursorKind.CASE_STMT:
                            labels.append(cls._toks(c_kids[0]) if c_kids else "")
                            curr = c_kids[1] if len(c_kids) > 1 else None
                        else:  # DEFAULT_STMT
                            labels.append(None)
                            curr = c_kids[0] if c_kids else None
                    return labels, curr

                for s in ch[1].get_children():
                    if s.kind in (CursorKind.CASE_STMT, CursorKind.DEFAULT_STMT):
                        # Flush the previous case group
                        if current_val is not None or current_stmts:
                            case_body = Seq(current_stmts) if len(current_stmts) > 1 else (current_stmts[0] if current_stmts else Seq())
                            cases.append(SwitchCase(current_val, case_body))
                            current_stmts = []

                        labels, first_stmt = unwrap_case_labels(s)
                        # Preceding stacked labels share an empty body
                        for lbl in labels[:-1]:
                            cases.append(SwitchCase(lbl, Seq()))
                        current_val = labels[-1]
                        if first_stmt:
                            conv_first = cls._convert(first_stmt)
                            if conv_first:
                                current_stmts.append(conv_first)
                    else:
                        conv_s = cls._convert(s)
                        if conv_s:
                            current_stmts.append(conv_s)

                if current_val is not None or current_stmts:
                    case_body = Seq(current_stmts) if len(current_stmts) > 1 else (current_stmts[0] if current_stmts else Seq())
                    cases.append(SwitchCase(current_val, case_body))

            return Switch(t(0), cases)
        if k == CursorKind.CXX_TRY_STMT:
            catches = [CatchClause(x.type.spelling or "...", x.spelling or None, cls._convert(list(x.get_children())[-1]))
                       for x in ch[1:] if x.kind == CursorKind.CXX_CATCH_STMT]
            return TryCatch(conv(0), catches)
        if k == CursorKind.CXX_THROW_EXPR: return Throw(t(0), c.location.line)
        if k == CursorKind.GOTO_STMT: return Goto(ch[0].spelling if ch else "unknown", c.location.line)
        if k == CursorKind.LABEL_STMT: return Label(c.spelling, conv(0), c.location.line)
        if k == CursorKind.RETURN_STMT: return Return(t(0) if ch else None, c.location.line)
        if k == CursorKind.BREAK_STMT: return Break(c.location.line)
        if k == CursorKind.CONTINUE_STMT: return Continue(c.location.line)

        raw = cls._toks(c).strip()
        return Action(raw, k.name, c.location.line) if raw else None

    @classmethod
    def build_from_c(cls, filepath: str, clang_args: Optional[List[str]] = None) -> "CustomAST":
        args = clang_args or (["-std=c++17"] if filepath.endswith((".cpp", ".cc")) else ["-std=gnu11"])
        abs_p = os.path.abspath(filepath)
        tu = Index.create().parse(abs_p, args=args, options=TranslationUnit.PARSE_DETAILED_PROCESSING_RECORD)
        stmts = [cls._convert(c) for c in tu.cursor.get_children()
                 if c.location.file and os.path.abspath(c.location.file.name) == abs_p and c.kind != CursorKind.INCLUSION_DIRECTIVE]
        return cls(Seq([s for s in stmts if s]))

    # -----------------------------------------------------------------------
    # 3. Traversal, Output & Blinding
    # -----------------------------------------------------------------------
    def print_tree(self):
        def _walk(n, prefix="", is_last=True):
            val = getattr(n, 'name', '') or getattr(n, 'raw_code', '') or getattr(n, 'guard', '') or getattr(n, 'target', '') or getattr(n, 'expr', '')
            print(f"{prefix}{'└── ' if is_last else '├── '}{n.__class__.__name__}: {val}")
            ch = n.get_children()
            for i, c in enumerate(ch):
                _walk(c, prefix + ("    " if is_last else "│   "), i == len(ch) - 1)
        if self.root: _walk(self.root)

    def to_code(self, output_filepath: Optional[str] = None) -> str:
        def _emit(n: ASTNode, ind=0) -> str:
            p = "    " * ind
            if isinstance(n, FunctionDef):
                return f"{p}{n.return_type} {n.name}({', '.join(n.params)}) {{\n{_emit(n.body, ind + 1)}\n{p}}}\n"
            if isinstance(n, Seq):
                return "\n".join(filter(None, (_emit(s, ind) for s in n.statements)))
            if isinstance(n, Action):
                c = n.raw_code
                return f"{p}{c if c.endswith((';', '}')) else c + ';'}"
            if isinstance(n, Goto): return f"{p}goto {n.target};"
            if isinstance(n, Label): return f"{' ' * max(0, (ind-1)*4)}{n.name}:\n{_emit(n.body, ind)}"
            if isinstance(n, Return): return f"{p}return {n.expr};" if n.expr else f"{p}return;"
            if isinstance(n, Break): return f"{p}break;"
            if isinstance(n, Continue): return f"{p}continue;"
            if isinstance(n, Throw): return f"{p}throw {n.exception_expr};"
            if isinstance(n, If):
                out = f"{p}if ({n.guard}) {{\n{_emit(n.then_branch, ind+1)}\n{p}}}"
                return out + (f" else {{\n{_emit(n.else_branch, ind+1)}\n{p}}}" if n.else_branch else "")
            if isinstance(n, While):
                return f"{p}while ({n.guard}) {{\n{_emit(n.body, ind+1)}\n{p}}}"
            if isinstance(n, Switch):
                body = "\n".join(f"{p}    {'case ' + c.value if c.value else 'default'}:\n{_emit(c.body, ind+2)}" for c in n.cases)
                return f"{p}switch ({n.condition}) {{\n{body}\n{p}}}"
            if isinstance(n, TryCatch):
                out = f"{p}try {{\n{_emit(n.try_body, ind+1)}\n{p}}}"
                for c in n.catches:
                    out += f" catch ({c.exception_type} {c.var_name or ''}) {{\n{_emit(c.body, ind+1)}\n{p}}}"
                return out
            return ""
        code = _emit(self.root) if self.root else ""
        if output_filepath:
            with open(output_filepath, "w") as f: f.write(code + "\n")
        return code

    def blind(self) -> "CustomAST":
        h = lambda txt: str(int(hashlib.md5(" ".join(txt.strip().rstrip(';').split()).encode()).hexdigest(), 16) % 10**9) if txt.strip() else "000000000"

        def strip_parens(s: str) -> str:
            s = s.strip()
            while s.startswith("(") and s.endswith(")"):
                d = 0
                balanced = True
                for ch in s[:-1]:
                    if ch == "(":
                        d += 1
                    elif ch == ")":
                        d -= 1
                    if d == 0:
                        balanced = False
                        break
                if balanced:
                    s = s[1:-1].strip()
                else:
                    break
            return s

        def blind_guard(g: str) -> str:
            g = strip_parens(g)
            if not g:
                return "true"
            if g in ("0", "false"):
                return "false"
            if g in ("1", "true"):
                return "true"

            # Parse top-level logical operators at balanced paren depth 0
            for op in ["||", "&&"]:
                d = 0
                for i in range(len(g) - len(op) + 1):
                    if g[i] == "(":
                        d += 1
                    elif g[i] == ")":
                        d -= 1
                    elif d == 0 and g[i:i + len(op)] == op:
                        left = blind_guard(g[:i])
                        right = blind_guard(g[i + len(op):])
                        return f"({left} {op} {right})"

            if g.startswith("!"):
                inner = strip_parens(g[1:])
                return f"!({blind_guard(inner)})"

            return f"pbool({h(g)})"

        def b_node(n):
            if not n:
                return None
            if isinstance(n, FunctionDef):
                return FunctionDef(n.name, "int", [], b_node(n.body))
            if isinstance(n, Seq):
                return Seq([x for x in (b_node(s) for s in n.statements) if x])
            if isinstance(n, If):
                return If(
                    blind_guard(n.guard),
                    b_node(n.then_branch),
                    b_node(n.else_branch) if n.else_branch else None
                )
            if isinstance(n, While):
                return While(blind_guard(n.guard), b_node(n.body))
            if isinstance(n, Switch):
                return Switch(
                    h(n.condition),
                    [
                        SwitchCase(
                            blind_guard(f"{n.condition} == {c.value}") if c.value else None,
                            b_node(c.body)
                        )
                        for c in n.cases
                    ]
                )
            if isinstance(n, Label):
                return Label(n.name, b_node(n.body), n.line)
            if isinstance(n, Return):
                return Return(f"pbool({h(n.expr)})" if n.expr else None, n.line)
            if isinstance(n, Action):
                return Action(f"pact({h(n.raw_code)})", "ABSTRACT_ACTION", n.line) if n.raw_code.strip().rstrip(';') else None
            if isinstance(n, TryCatch):
                return TryCatch(
                    b_node(n.try_body),
                    [CatchClause(c.exception_type, c.var_name, b_node(c.body)) for c in n.catches]
                )
            if isinstance(n, CatchClause):
                return CatchClause(n.exception_type, n.var_name, b_node(n.body))
            return n

        headers = [Action("bool pbool(int id)", "HEADER"), Action("void pact(int id)", "HEADER")]
        blinded = b_node(self.root)
        return CustomAST(Seq(headers + (blinded.statements if isinstance(blinded, Seq) else [blinded])))