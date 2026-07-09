import re
from typing import List

from conversionSymbolic.CFGKAT import (
    Exp, Seq, If, While, Try, Action, Goto, Label as LabelNode, 
    Break, Return, Throw, 
    BExp, PBoolNode, ZeroNode, OneNode, OrNode, AndNode, NotNode
)

class AstToCfgkatCompiler:
    def extract_action_id(self, pact_text: str) -> int:
        clean_id = "".join(filter(str.isdigit, str(pact_text)))
        return int(clean_id) if clean_id else 0

    def parse_condition_tree(self, node) -> BExp:
        if node is None:
            return OneNode()
        
        raw_text = (getattr(node, 'text', '') or '').strip().strip('(').strip(')').strip()
        if raw_text.lower() in ["true", "1"]:
            return OneNode()
        if raw_text.lower() in ["false", "0"]:
            return ZeroNode()

        if node.type == "pbool":
            text_val = None
            if node.children and len(node.children) > 0:
                text_val = node.children[0].text
            if not text_val:
                text_val = getattr(node, 'text', None)
                
            text_str = str(text_val or "").strip()
            
            # Extract numbers safely from expressions like 'pbool(967300050)'
            match = re.search(r'\d+', text_str.lower())
            if match:
                digit_id = match.group()
                if digit_id == "1": return OneNode()
                if digit_id == "0": return ZeroNode()
                return PBoolNode(bexp=f"b{digit_id}")
                
            inner_content = text_str.replace("pbool(", "").replace(")", "").strip()
            if not inner_content or inner_content in ["1", "true"]: return OneNode()
            if inner_content in ["0", "false"]: return ZeroNode()
            return PBoolNode(bexp=inner_content)

        if node.type in ["parenthesized_expression", "expression_statement"]:
            valid_children = [c for c in node.children if c is not None and c.type not in ["(", ")", ";"]]
            if valid_children:
                return self.parse_condition_tree(valid_children[0])

        if node.type == "unary_expression" and node.children:
            if node.children[0].type == "!":
                return NotNode(eb=self.parse_condition_tree(node.children[1]))

        if node.type == "binary_expression" and len(node.children) >= 3:
            left = self.parse_condition_tree(node.children[0])
            op = node.children[1].type
            right = self.parse_condition_tree(node.children[2])
            
            if op == "&&":
                return AndNode(eb1=left, eb2=right)
            if op == "||":
                return OrNode(eb1=left, eb2=right)

        if hasattr(node, 'children') and node.children:
            for child in node.children:
                if child and child.type in ["pbool", "binary_expression", "unary_expression", "parenthesized_expression"]:
                    return self.parse_condition_tree(child)

        return OneNode()

    def mk_flat_sequence(self, expressions: List[Exp]) -> Exp:
        active_exprs = [e for e in expressions if e is not None]
        if not active_exprs:
            return None
            
        current = active_exprs[-1]
        for expr in reversed(active_exprs[:-1]):
            current = Seq(expr, current)
        return current

    def compile_node(self, node) -> Exp:
        if node is None:
            return None

        if node.type in "headers":
            return None

        # 1. Structural Block Containers
        if node.type in ["translation_unit", "function_definition", "compound_statement"]:
            expressions = []
            for child in node.children:
                if child is not None and child.type not in ["{", "}", "(", ")", ";", "func_name"]:
                    compiled_child = self.compile_node(child)
                    if compiled_child is not None:
                        expressions.append(compiled_child)
            return self.mk_flat_sequence(expressions)

        # 2. Conditionals (If-Then-Else)
        if node.type == "if_statement":
            guard_formula = self.parse_condition_tree(node.children[1])
            then_body = self.compile_node(node.children[2]) if len(node.children) > 2 else None
            
            else_body = None
            for child in node.children:
                if child and child.type == "else_clause":
                    else_body = self.compile_node(child.children[1])
            
            # Map completely missing branches cleanly to None (the structural identity / skip)
            # instead of corrupting the execution trace with synthetic breaks!
            if then_body is None: 
                then_body = None
            if else_body is None: 
                else_body = None
            
            return If(cond=guard_formula, e1=then_body, e2=else_body)

        # 3. Loops (While & Desugared Loops)
        if node.type == "while_statement":
            guard_formula = self.parse_condition_tree(node.children[1])
            body = self.compile_node(node.children[2]) if len(node.children) > 2 else None
            if body is None:
                body = Break()
            return While(cond=guard_formula, body=body)

        if node.type == "for_statement":
            pbool_child = None
            for child in node.children:
                if child and child.type == "pbool":
                    pbool_child = child
                    break
            
            guard_formula = self.parse_condition_tree(pbool_child) if pbool_child else OneNode()
            pact_nodes = [c for c in node.children if c is not None and c.type == "pact"]
            body_node = node.children[-1] if node.children[-1].type not in [";", ")"] else None
            
            compiled_body = self.compile_node(body_node) if body_node else Break()
            
            if len(pact_nodes) >= 2:
                init_action = self.compile_node(pact_nodes[0])
                update_action = self.compile_node(pact_nodes[1])
                loop_node = While(cond=guard_formula, body=Seq(compiled_body, update_action))
                return Seq(init_action, loop_node)
                
            return While(cond=guard_formula, body=compiled_body)

        if node.type == "do_statement":
            body = self.compile_node(node.children[1])
            pbool_node = next((c for c in node.children if c is not None and c.type == "parenthesized_expression"), None)
            guard_formula = self.parse_condition_tree(pbool_node) if pbool_node else OneNode()
            return Seq(body, While(cond=guard_formula, body=body))

        # 4. Exception Handling
        if node.type == "try_statement":
            # 1. Compile the try block's internal body normally
            try_body_node = next((c for c in node.children if c and c.type == "compound_statement"), None)
            compiled_try = self.compile_node(try_body_node)
            
            # 2. LOOK AT THE NEXT SIBLING: Go up to the parent to find the catch block sitting next to us
            compiled_catch = None
            if hasattr(node, 'parent') and node.parent:
                siblings = node.parent.children
                try_idx = next((idx for idx, c in enumerate(siblings) if c == node), -1)
                
                # Find the next non-trivial sibling node
                next_idx = try_idx + 1
                while next_idx < len(siblings) and (siblings[next_idx] is None or siblings[next_idx].type in [";"]):
                    next_idx += 1
                
                # If the next sibling is our catch_statement, compile it!
                if next_idx < len(siblings) and siblings[next_idx].type == "catch_statement":
                    catch_node = siblings[next_idx]
                    catch_body_node = next((c for c in catch_node.children if c and c.type == "compound_statement"), None)
                    compiled_catch = self.compile_node(catch_body_node)

            return Try(body=compiled_try, handler=compiled_catch)

        if node.type in ["throw_statement", "throw"]:
            return Throw()
            
        # 3. Skip standalone catch statements so they don't print twice
        if node.type == "catch_statement":
            return None

        # 5. Primitives, Controls, and Jumps
        if node.type == "pact":
            text_val = node.children[0].text if node.children else getattr(node, 'text', None)
            action_id = self.extract_action_id(text_val)
            return Action(pact=f"p{action_id}")

        if node.type in ["break_statement", "break"]:
            return Break()

        if node.type in ["return_statement", "return"]:
            return Return()

        if node.type == "goto_statement":
            lbl_node = next(c for c in node.children if c and c.type in ["identifier", "statement_identifier"])
            return Goto(label=str(lbl_node.text).strip())

        if node.type == "labeled_statement":
            lbl_node = node.children[0]
            lbl_text = str(lbl_node.text).strip()
            label_prefix = LabelNode(lbl_text)
            
            stmt_remainder = [self.compile_node(c) for c in node.children if c and c.type not in ["statement_identifier", ":"]]
            active_remainder = [r for r in stmt_remainder if r is not None]
            
            if active_remainder:
                return Seq(label_prefix, self.mk_flat_sequence(active_remainder))
            return label_prefix

        # Sanitizer Gate for unhandled AST leaves
        node_text = (getattr(node, 'text', '') or '').strip().rstrip(';')
        if node_text and not any(token in node.type for token in ["comment", "ERROR", "parameter", "type"]):
            fallback_hash = abs(hash(node_text)) % 10**9
            return Action(pact=f"p{fallback_hash}")

        return None
