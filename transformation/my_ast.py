from tree_sitter import Language, Parser
import tree_sitter_c as tsc
import hashlib

C_LANGUAGE = Language(tsc.language())
parser = Parser(C_LANGUAGE)

class Node:
    def __init__(self, node_type, text=None, parent=None):
        self.type = node_type
        self.text = text
        self.parent = parent
        self.children = []
    
    def copy(self, parent=None):
        new_node = Node(self.type, self.text, parent)
        new_node.children = [child.copy(parent=new_node) for child in self.children]
        return new_node

class MyAst:
    def __init__(self, root=None):
        self.root = root

    def copy(self):
        return MyAst(self.root.copy())

    def build_from_c_code(self, code):
        if isinstance(code, str):
            code = code.encode('utf-8')
            
        tree = parser.parse(code)

        def map_node(ts_node, parent=None):
            text = None
            if len(ts_node.children) == 0:
                text = ts_node.text.decode('utf-8')
            elif ts_node.type in ['string_literal', 'char_literal', 'preproc_arg', 'comment']:
                text = ts_node.text.decode('utf-8')

            my_node = Node(
                node_type=ts_node.type,
                text=text,
                parent=parent
            )

            for child in ts_node.children:
                my_node.children.append(map_node(child, parent=my_node))
            
            return my_node

        self.root = map_node(tree.root_node)

    def print_tree(self, node=None, indent=0):
        node = node or self.root
        text_val = f": '{node.text}'" if node.text else ""
        
        print("    " * indent + f"   {node.type}{text_val}")
        for child in node.children:
            self.print_tree(child, indent + 1)

    def to_code(self, node=None, indent=0, start_of_line=True, parent_type=None, is_last_child=False):
        node = node or self.root
        code = ""
        
        if node.text is not None:
            prefix = ("    " * indent) if start_of_line else ""

            # Logic for preprocessor stuff
            is_end_of_preproc = False
            if parent_type and parent_type.startswith("preproc"):
                if is_last_child:
                    is_end_of_preproc = True

            # newlines
            if node.type in [";", "{", "}", "comment"] or is_end_of_preproc:
                return prefix + node.text + "\n"
            
            if node.type == ":":
                return prefix + node.text + " "
            
            return prefix + node.text + " "

        num_children = len(node.children)
        for i, child in enumerate(node.children):
            child_indent = indent
            if node.type == "compound_statement" and child.type not in ["{", "}"]:
                child_indent = indent + 1
            
            child_code = self.to_code(
                node=child, 
                indent=child_indent, 
                start_of_line=start_of_line,
                parent_type=node.type,
                is_last_child=(i == num_children - 1)
            )
            
            code += child_code
            start_of_line = child_code.endswith("\n")
            
        return code
    
    def remove_comments(self, node=None):
        if node is None: node = self.root
        node.children = [c for c in node.children if "comment" not in c.type.lower()]
        for child in node.children:
            self.remove_comments(child)

    def remove_preprocessor(self, node=None):
        if node is None: node = self.root
        blacklist = ["#if", "#ifdef", "#ifndef", "#else", "#elif", "#endif", "#define", "#undef", "#include", "#pragma"]
        
        new_children = []
        for child in node.children:
            self.remove_preprocessor(child)
            txt = self.to_code(child).strip()
            
            if "preproc" in child.type:
                skip_count = 0
                if child.type in ["preproc_if", "preproc_ifdef", "preproc_ifndef", "preproc_elif"]:
                    skip_count = 2
                else:
                    skip_count = 1

                valid_count = 0
                for inner in child.children:
                    inner_txt = self.to_code(inner).strip()
                    if not any(inner_txt.startswith(b) for b in blacklist):
                        valid_count += 1
                        if skip_count > 0 and valid_count == 1:
                            continue
                        inner.parent = node
                        new_children.append(inner)

            elif any(txt.startswith(b) for b in blacklist):
                if child.children:
                    for inner in child.children:
                        if not any(self.to_code(inner).strip().startswith(b) for b in blacklist):
                            inner.parent = node
                            new_children.append(inner)
                continue

            else:
                new_children.append(child)
        
        node.children = new_children

    def blind(self):
        # Replace the ast with a drastically simplified version
        # We preserve: if/else, while, do while, for, break, return, goto l, label l, 
        # throw, try/catch, false, true, &&, ||, !
        def blind_rec(self, node=None):
            if node is None:
                self.remove_comments()
                self.remove_preprocessor()
                node = self.root
                headers = ["bool pbool(int);\n", "void pact(int);\n\n"]
                for h_text in reversed(headers):
                    node.children.insert(0, Node("headers", text=h_text, parent=node))

            def get_hash(t):
                return str(int(hashlib.md5(t.encode()).hexdigest(), 16) % 10**9) if t else "000000000"

            def to_pbool(n, semi=False):
                raw = "".join(self.to_code(n)).strip().rstrip(';')
                combined = " ".join(raw.replace("(", "").replace(")", "").split())
                if combined in ["0", "false", "1", "true"]:
                    n.type = "pbool"
                    n.text = None
                    if semi:
                        n.children = [Node("id", text=f"{combined}", parent=n), Node(";", text=";", parent=n)]
                    else:
                        n.children = [Node("id", text=f"{combined}", parent=n)]
                else:
                    hash_val = get_hash(combined)
                    n.type = "pbool"
                    n.text = None
                    if semi:
                        n.children = [Node("id", text=f"pbool({hash_val})", parent=n), Node(";", text=";", parent=n)]
                    else:
                        n.children = [Node("id", text=f"pbool({hash_val})", parent=n)]
                return n

            def to_pact(n, semi=False):
                combined = "".join(self.to_code(n)).strip().rstrip(';')
                hash_val = get_hash(combined)
                n.type = "pact"
                n.text = None
                if semi:
                    n.children = [Node("id", text=f"pact({hash_val})", parent=n), Node(";", text=";", parent=n)]
                else:
                    n.children = [Node("id", text=f"pact({hash_val})", parent=n)]
                return n

            def find_child_with_type(root, target_type):
                if not root: return None
                for c in root.children:
                    if c.type == target_type:
                        return c
                return None
            
            def find_child_with_type_rec(root, target_type):
                if not root: return None
                for c in root.children:
                    if c.type == target_type:
                        return c
                    res = find_child_with_type_rec(c, target_type)
                    if res:
                        return res
                return None

            def blind_bool(n):
                if n is None:
                    return
                
                if n.type == "parenthesized_expression":
                    inner = next((c for c in n.children if c.type not in ["(", ")"]), None)
                    if inner:
                        blind_bool(inner)
                    return
                elif n.type == "unary_expression":
                    if n.children[0].type == "!":
                        blind_bool(n.children[1])
                    else:
                        to_pbool(n)
                elif n.type == "binary_expression":
                    l = n.children[0]
                    op = n.children[1]
                    r = n.children[2]
                    if op.type == "&&" or op.type == "||":
                        blind_bool(l)
                        blind_bool(r)
                    else:
                        to_pbool(n)
                else:
                    to_pbool(n)

            if node.type == "headers": return

            #1 function defintions. We transform them into simpler forms
            if node.type == "function_definition":
                decl = find_child_with_type_rec(node, "function_declarator")
                body = find_child_with_type(node, "compound_statement")
                if decl:
                    fname = find_child_with_type(decl, "identifier")
                    # Replace with a very simple declaration node
                    new_decl = Node("func_name", text="int " + fname.text + "()" if fname else "int func()", parent=node)
                    node.children = [new_decl]
                    if body: node.children.append(body)
                if body: blind_rec(self, body)
                return

            #2 for loops
            if node.type == "for_statement":
                semi_colon_count = 0
                for i in range(len(node.children)): 
                    if semi_colon_count == 1:
                        if node.children[i].type != ";":
                            blind_bool(node.children[i])
                        semi_colon_count += 1
                    else:
                        blind_rec(self, node.children[i])
                    if node.children[i].type == ';':
                        semi_colon_count += 1
                    elif find_child_with_type_rec(node.children[i], ";") != None:
                        semi_colon_count += 1
                return

            #3 if else
            if node.type == "if_statement":
                cond = node.children[1].children[1]
                cond = blind_bool(cond)
                if len(node.children) > 2:
                    body = node.children[2]
                blind_rec(self, body)
                else_clause = find_child_with_type(node, "else_clause")
                if else_clause and len(else_clause.children) > 1:
                    else_body = else_clause.children[1]
                    blind_rec(self, else_body)
                return
            
            #4 while
            elif node.type == "while_statement":
                cond = node.children[1].children[1]
                cond = blind_bool(cond)
                if len(node.children) > 2:
                    body = node.children[2]
                blind_rec(self, body)
                return
            
            #5 do
            elif node.type == "do_statement":
                body = node.children[1]
                blind_rec(self, body)
                while_index = 0
                for i in range(len(node.children)):
                    if node.children[i].type == "while":
                        while_index = i
                        break
                while_cond = node.children[while_index + 1].children[1]
                blind_bool(while_cond)
                return

            #6 return
            elif node.type == "return_statement":
                ret_value = node.children[1]
                if ret_value.type != ";":
                    blind_bool(ret_value)
                return
            
            #7 Switch
            elif node.type == "switch_statement":
                # Do NOT call blind_bool on the selector (x); leave it clean
                # so case_statement can read the raw identifier (e.g. "x")
                body = find_child_with_type(node, "compound_statement")
                if body:
                    blind_rec(self, body)
                return

            # 8. Case / Default Clauses
            elif node.type == "case_statement":
                selector_txt = ""
                switch_node = node.parent.parent if (node.parent and node.parent.parent) else None
                if switch_node and switch_node.type == "switch_statement":
                    paren_node = find_child_with_type(switch_node, "parenthesized_expression")
                    if paren_node:
                        inner = next((c for c in paren_node.children if c.type not in ["(", ")"]), None)
                        if inner:
                            selector_txt = self.to_code(inner).strip()

                colon_seen = False
                for idx, child in enumerate(list(node.children)):
                    if child.type in ["case", "default"]:
                        continue
                    if child.type == ":":
                        colon_seen = True
                        continue

                    if not colon_seen:
                        if selector_txt:
                            # Synthesize (selector == case_val) binary_expression
                            bin_node = Node("binary_expression", parent=node)
                            bin_node.children = [
                                Node("identifier", text=selector_txt, parent=bin_node),
                                Node("==", text="==", parent=bin_node),
                                child
                            ]
                            child.parent = bin_node
                            blind_bool(bin_node)
                            node.children[idx] = bin_node
                        else:
                            blind_bool(child)
                    else:
                        blind_rec(self, child)
                return
            
            #9 statements
            elif node.type in ["declaration", "expression_statement", "update_expression", "assignment_expression", "comma_expression"]:
                
                # FIX: If it's a global declaration outside a function body, completely drop it!
                if node.type == "declaration" and node.parent and node.parent.type == "translation_unit":
                    # Remove it from tree representation list entirely
                    if node in node.parent.children:
                        node.parent.children.remove(node)
                    return

                # Check if expression statement is not just a ";". If so, remove it
                if node.type == "expression_statement":
                    if len(node.children) == 1 and self.to_code(node.children[0]).strip() == ";":
                        return
                        
                # Check if there is a semicolon at the end. If so, keep it
                to_pact(node, semi=(node.children and self.to_code(node.children[-1]).strip() == ";"))
                return

            #10 goto and label
            elif node.type in ["labeled_statement", "goto_statement"]:
                for child in node.children:
                    if child.type not in ["statement_identifier", "identifier"] and self.to_code(child).strip() not in ["goto", ":"]:
                        blind_rec(self, child)
                return

            if self.to_code(node).strip() in ["break", "throw", "continue"]: return
            for child in list(node.children): blind_rec(self, child)
        blind_rec(self)