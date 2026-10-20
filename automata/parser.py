import re
from typing import List, Optional

from automata.CFGKAT import (
    Exp, Seq as CfgSeq, If as CfgIf, While as CfgWhile, Try as CfgTry, 
    Action as CfgAction, Switch as CfgSwitch, Goto as CfgGoto, 
    Label as CfgLabel, Break as CfgBreak, Return as CfgReturn, 
    Throw as CfgThrow, Continue as CfgContinue, Skip,
    BExp, PBoolNode, ZeroNode, OneNode, OrNode, AndNode, NotNode
)
from transformationCLANG.custom_AST import (
    CustomAST, ASTNode, Seq, FunctionDef, Action, Goto, Label, 
    Return, Break, Continue, If, While, Switch, SwitchCase, 
    Throw, TryCatch, CatchClause
)


class AstToCfgkatCompiler:
    # -----------------------------------------------------------------------
    # 1. Condition Parser (guard string -> BExp)
    # -----------------------------------------------------------------------
    def parse_condition(self, guard: str) -> BExp:
        """Parses a blinded boolean guard string into a CFGKAT BExp AST."""
        if not guard:
            return OneNode()
        s = guard.strip()

        # Unwrap matching outer parentheses
        while s.startswith("(") and s.endswith(")"):
            depth = 0
            wrapped = True
            for ch in s[:-1]:
                if ch == "(": depth += 1
                elif ch == ")": depth -= 1
                if depth == 0:
                    wrapped = False
                    break
            if wrapped:
                s = s[1:-1].strip()
            else:
                break

        if s.lower() in ["1", "true"]:
            return OneNode()
        if s.lower() in ["0", "false"]:
            return ZeroNode()

        # Parse top-level || and && (lowest precedence first)
        for op, node_cls in [("||", OrNode), ("&&", AndNode)]:
            depth = 0
            for i in range(len(s) - len(op) + 1):
                if s[i] == "(": depth += 1
                elif s[i] == ")": depth -= 1
                elif depth == 0 and s[i:i + len(op)] == op:
                    left = self.parse_condition(s[:i])
                    right = self.parse_condition(s[i + len(op):])
                    if op == "||":
                        return OrNode(eb1=left, eb2=right)
                    else:
                        return AndNode(eb1=left, eb2=right)

        # Parse top-level negation '!'
        if s.startswith("!"):
            return NotNode(eb=self.parse_condition(s[1:]))

        # Extract leaf predicate identifier (e.g. 'pbool(65236688)' -> 'b65236688')
        digits = "".join(filter(str.isdigit, s))
        if digits:
            if digits == "1": return OneNode()
            if digits == "0": return ZeroNode()
            return PBoolNode(bexp=f"b{digits}")

        return PBoolNode(bexp=s)

    # -----------------------------------------------------------------------
    # 2. Sequence Helper
    # -----------------------------------------------------------------------
    def mk_flat_sequence(self, expressions: List[Exp]) -> Optional[Exp]:
        active = [e for e in expressions if e is not None]
        if not active:
            return None
        current = active[-1]
        for expr in reversed(active[:-1]):
            current = CfgSeq(expr, current)
        return current

    # -----------------------------------------------------------------------
    # 3. Main Compiler Dispatch
    # -----------------------------------------------------------------------
    def compile_node(self, node: Optional[ASTNode]) -> Optional[Exp]:
        if node is None:
            return None

        # Filter out global header prototypes
        if isinstance(node, Action) and node.kind_name == "HEADER":
            return None

        # 1. Structural Sequences & Functions
        if isinstance(node, FunctionDef):
            return self.compile_node(node.body)

        if isinstance(node, Seq):
            compiled_children = [self.compile_node(s) for s in node.statements]
            return self.mk_flat_sequence(compiled_children)

        # 2. Conditionals (If-Then-Else)
        if isinstance(node, If):
            guard_formula = self.parse_condition(node.guard)
            then_body = self.compile_node(node.then_branch)
            else_body = self.compile_node(node.else_branch) if node.else_branch else None
            return CfgIf(cond=guard_formula, e1=then_body, e2=else_body)

        # 3. Loops (While)
        if isinstance(node, While):
            guard_formula = self.parse_condition(node.guard)
            body = self.compile_node(node.body)
            return CfgWhile(cond=guard_formula, body=body if body is not None else Skip())

        # 4. Switch Statements
        if isinstance(node, Switch):
            cases = []
            default_body = None
            for c in node.cases:
                compiled_body = self.compile_node(c.body)
                if c.value is None or c.value == "":
                    default_body = compiled_body
                else:
                    cond = self.parse_condition(c.value)
                    cases.append((cond, compiled_body))
            return CfgSwitch(cases=cases, default=default_body)

        # 5. Exception Handling
        if isinstance(node, TryCatch):
            compiled_try = self.compile_node(node.try_body)
            compiled_catches = [self.compile_node(c.body) for c in node.catches]
            handler = self.mk_flat_sequence(compiled_catches)
            return CfgTry(body=compiled_try, handler=handler)

        if isinstance(node, Throw):
            return CfgThrow()

        # 6. Jumps & Control Exits
        if isinstance(node, Goto):
            return CfgGoto(label=str(node.target).strip())

        if isinstance(node, Label):
            lbl_prefix = CfgLabel(str(node.name).strip())
            body_compiled = self.compile_node(node.body)
            if body_compiled is not None:
                return CfgSeq(lbl_prefix, body_compiled)
            return lbl_prefix

        if isinstance(node, Return):
            return CfgReturn()

        if isinstance(node, Break):
            return CfgBreak()

        if isinstance(node, Continue):
            return CfgContinue()

        # 7. Actions (pact(<hash>) -> Action("p<hash>"))
        if isinstance(node, Action):
            digits = "".join(filter(str.isdigit, node.raw_code))
            action_id = digits if digits else str(abs(hash(node.raw_code)) % 10**9)
            return CfgAction(pact=f"p{action_id}")

        return None

    def compile(self, ast: CustomAST) -> Optional[Exp]:
        """Entry point to compile a CustomAST root into a CFGKAT Exp."""
        return self.compile_node(ast.root)