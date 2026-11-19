import os, re, hashlib
from typing import Optional, List, Tuple, Dict
from dataclasses import dataclass, field
from typing import List, Optional, Tuple
import clang.cindex
import ctypes
from clang.cindex import CursorKind, Index, TranslationUnit, CompilationDatabase, conf, Cursor

conf.lib.clang_Cursor_Evaluate.argtypes = [Cursor]
conf.lib.clang_Cursor_Evaluate.restype = ctypes.c_void_p
conf.lib.clang_EvalResult_getKind.argtypes = [ctypes.c_void_p]
conf.lib.clang_EvalResult_getKind.restype = ctypes.c_int
conf.lib.clang_EvalResult_getAsInt.argtypes = [ctypes.c_void_p]
conf.lib.clang_EvalResult_getAsInt.restype = ctypes.c_longlong
conf.lib.clang_EvalResult_getAsStr.argtypes = [ctypes.c_void_p]
conf.lib.clang_EvalResult_getAsStr.restype = ctypes.c_char_p
conf.lib.clang_EvalResult_dispose.argtypes = [ctypes.c_void_p]

def _eval_expr(node) -> str:
    if node.kind == CursorKind.CALL_EXPR:
        kids = [_eval_expr(c) for c in node.get_children()]
        return f"{kids[0]}({', '.join(filter(None, kids[1:]))})" if kids else node.spelling
    if node.spelling:
        return node.spelling
    res = conf.lib.clang_Cursor_Evaluate(node)
    if res:
        k = conf.lib.clang_EvalResult_getKind(res)
        if k == 1:    # CXEval_Int (covers int, bool, char, enum, sizeof)
            val = str(conf.lib.clang_EvalResult_getAsInt(res))
        elif k == 2:  # CXEval_Float
            val = str(conf.lib.clang_EvalResult_getAsDouble(res))
        elif k == 4:  # CXEval_StrLiteral
            raw = conf.lib.clang_EvalResult_getAsStr(res)
            val = f'"{raw.decode("utf-8", errors="replace")}"' if raw else '""'
        else:
            val = ""
        conf.lib.clang_EvalResult_dispose(res)
        if val:
            return val
    return " ".join(filter(None, (_eval_expr(c) for c in node.get_children())))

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
    name: str; 
    return_type: str; 
    params: List[str] = field(default_factory=list); 
    body: ASTNode = field(default_factory=Seq)
    def get_children(self): return [self.body]

@dataclass
class Action(ASTNode):
    raw_code: str; 
    kind_name: str = "ACTION"

@dataclass
class Label(ASTNode):
    name: str; 
    body: ASTNode; 
    def get_children(self): return [self.body]

@dataclass
class Goto(ASTNode): target: str
@dataclass
class Return(ASTNode): expr: Optional[str] = None
@dataclass
class Break(ASTNode): pass

@dataclass
class Continue(ASTNode): pass

@dataclass
class Throw(ASTNode): exception_expr: str

@dataclass
class If(ASTNode):
    guard: str; 
    then_branch: ASTNode; 
    else_branch: Optional[ASTNode] = None
    def get_children(self): return [self.then_branch] + ([self.else_branch] if self.else_branch else [])

@dataclass
class While(ASTNode):
    guard: str; 
    body: ASTNode
    def get_children(self): return [self.body]

@dataclass
class SwitchCase(ASTNode):
    value: Optional[str]; 
    body: ASTNode
    def get_children(self): return [self.body]

@dataclass
class Switch(ASTNode):
    condition: str; 
    cases: List[SwitchCase] = field(default_factory=list)
    def get_children(self): return self.cases

@dataclass
class CatchClause(ASTNode):
    exception_type: str; 
    var_name: Optional[str]; 
    body: ASTNode
    def get_children(self): return [self.body]

@dataclass
class TryCatch(ASTNode):
    try_body: ASTNode; 
    catches: List[CatchClause] = field(default_factory=list)
    def get_children(self): return [self.try_body] + self.catches

class CustomAST:
    def __init__(self, root: Optional[ASTNode] = None):
        self.root = root

    @classmethod
    def _toks(cls, cursor) -> str:
        toks = [t.spelling for t in cursor.get_tokens()]
        if toks:
            s = " ".join(toks)
            s = re.sub(r'\s+([,;:\)\]])', r'\1', s)
            s = re.sub(r'([\(\[])\s+', r'\1', s)
            s = re.sub(r'<\s*([a-zA-Z0-9_\.]+)\s*>', r'<\1>', s)
            return re.sub(r'\s*(\+\+|--)\s*', r'\1', s)
        return _eval_expr(cursor)

    @classmethod
    def _convert(cls, c, expand_macros) -> Optional[ASTNode]:
        kind, children = c.kind, list(c.get_children())
        t = lambda idx: cls._toks(children[idx]) if len(children) > idx else "true"
        conv = lambda idx: cls._convert(children[idx], expand_macros) if len(children) > idx else Seq()

        def is_from_macro(node) -> bool:
            return not node.location.file or not any(True for _ in node.get_tokens())

        if not expand_macros and is_from_macro(c):
            return Action("Macro()", "MACRO")
        if kind == CursorKind.StmtExpr:
            return conv(0)
        if kind == CursorKind.FUNCTION_DECL:
            params = [f"{p.type.spelling} {p.spelling}".strip() for p in children if p.kind == CursorKind.PARM_DECL]
            body = next((cls._convert(p, expand_macros) for p in children if p.kind == CursorKind.COMPOUND_STMT), Seq())
            return FunctionDef(c.spelling, c.result_type.spelling, params, body)
        if kind == CursorKind.COMPOUND_STMT:
            return Seq([s for s in (cls._convert(x, expand_macros) for x in children) if s])
        if kind == CursorKind.IF_STMT:
            return If(t(0), conv(1), cls._convert(children[2], expand_macros) if len(children) > 2 else None)
        if kind == CursorKind.WHILE_STMT:
            return While(t(0), conv(1))
        if kind == CursorKind.FOR_STMT:
            body = cls._convert(children[-1], expand_macros) if children else Seq()
            init = cls._convert(children[0], expand_macros) if len(children) > 1 and children[0].kind in (CursorKind.DECL_STMT, CursorKind.BINARY_OPERATOR) else None
            cond = t(1 if init else 0) if len(children) > (2 if init else 1) else "true"
            inc = cls._convert(children[-2], expand_macros) if len(children) > 2 else None
            loop = While(cond, Seq([body] + ([inc] if inc else [])))
            return Seq([init, loop]) if init else loop
        if kind == CursorKind.DO_STMT:
            b = conv(0); return Seq([b, While(t(1), b)])
        if kind == CursorKind.SWITCH_STMT:
            cases = []
            for s in (children[1].get_children() if len(children) > 1 else []):
                while s and s.kind in (CursorKind.CASE_STMT, CursorKind.DEFAULT_STMT):
                    kids = list(s.get_children())
                    is_case = s.kind == CursorKind.CASE_STMT
                    cases.append(SwitchCase(cls._toks(kids[0]) if is_case and kids else None, Seq([])))
                    s = kids[1 if is_case else 0] if len(kids) > (1 if is_case else 0) else None
                if s and cases and (stmt := cls._convert(s, expand_macros)):
                    cases[-1].body.statements.append(stmt)
            return Switch(t(0), cases)
        if kind == CursorKind.GOTO_STMT: return Goto(children[0].spelling if children else "unknown")
        if kind == CursorKind.LABEL_STMT: return Label(c.spelling, conv(0))
        if kind == CursorKind.RETURN_STMT: return Return(t(0) if children else None)
        if kind == CursorKind.BREAK_STMT: return Break()
        if kind == CursorKind.CONTINUE_STMT: return Continue()
        raw = cls._toks(c).strip()
        return Action(raw, kind.name) if raw else None

    @classmethod
    def build_from_c(
        cls,
        filepath: str,
        compdb_dir: Optional[str] = None,
        clang_args: Optional[List[str]] = None,
        expand_macros: bool = False
    ) -> Tuple[Optional["CustomAST"], bool]:
        abs_path = os.path.abspath(filepath)
        args = clang_args or ["-std=gnu11"]

        if compdb_dir:
            abs_db = os.path.abspath(compdb_dir)
            try:
                cmds = CompilationDatabase.fromDirectory(abs_db).getCompileCommands(abs_path)
            except Exception:
                cmds = None

            if not cmds:
                return None, True

            cmd = cmds[0]
            work_dir = cmd.directory
            raw_args = list(cmd.arguments)[1:]

            filtered = [f"-working-directory={work_dir}"]
            skip_next = False
            for arg in raw_args:
                if skip_next:
                    skip_next = False
                    continue
                if arg == "-c":
                    continue
                if arg == "-o":
                    skip_next = True
                    continue
                if os.path.normpath(os.path.join(work_dir, arg)) == abs_path:
                    continue
                filtered.append(arg)
            args = filtered

        tu = Index.create().parse(abs_path, args=args)

        if any(d.severity in (clang.cindex.Diagnostic.Error, clang.cindex.Diagnostic.Fatal) for d in tu.diagnostics):
            return None, True

        valid_stmts = []
        for c in tu.cursor.get_children():
            if not c.location.file or os.path.abspath(c.location.file.name) != abs_path:
                continue
            if c.kind == CursorKind.INCLUSION_DIRECTIVE:
                continue

            try:
                converted = cls._convert(c, expand_macros)
                if converted:
                    valid_stmts.append(converted)
            except Exception:
                return None, True

        return cls(Seq(valid_stmts)), False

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
                for child in s[:-1]:
                    if child == "(":
                        d += 1
                    elif child == ")":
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
                return Label(n.name, b_node(n.body))
            if isinstance(n, Return):
                return Return(f"pbool({h(n.expr)})" if n.expr else None)
            if isinstance(n, Action):
                return Action(f"pact({h(n.raw_code)})", "ABSTRACT_ACTION") if n.raw_code.strip().rstrip(';') else None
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