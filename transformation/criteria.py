def get_labels_gotos(node=None, depth=0, cur_path=None):
    if cur_path is None:
        cur_path = []

    sequence = []
    
    if node.type == "labeled_statement":
        sequence.append({
            "type": "label",
            "name": node.children[0].text,
            "depth": depth,
            "path": cur_path
        })
    elif node.type == "goto_statement":
        sequence.append({
            "type": "goto",
            "target": node.children[1].text,
            "depth": depth,
            "path": cur_path
        })
    
    for child in node.children:
        sequence.extend(get_labels_gotos(child, depth + 1, cur_path + [node]))
    
    return sequence

def check_criteria(ast, debug=False):
    sequence = get_labels_gotos(node=ast.root)
    # Keep order as they appear in the sequence
    for i,s in enumerate(sequence):
        s['index'] = i
    gotos = [s for s in sequence if s['type'] == 'goto']
    labels = [s for s in sequence if s['type'] == 'label']

    # Criteria 1 (no gotos or labels)
    if not gotos or not labels:
        if debug:
            print("Criteria 1 not met: Missing gotos or labels")
        return (False,1)

    # Criteria 2 (labels at depth of function declaration)
    for label in labels:
        path = label['path']
        if len(path) == 2:
            if path[0].type != 'function_definition':
                if debug:
                    print(f"Criteria 2 not met: Label '{label['name']}' is not nested directly under function declaration")
                return (False,2)
        elif len(path) == 3:
            if path[1].type != 'function_definition':
                if debug:
                    print(f"Criteria 2 not met: Label '{label['name']}' is not nested directly under function declaration")
                return (False,2)
        else:
            if debug:
                print(f"Criteria 2 not met: Label '{label['name']}' isn't nested directly under function declaration, found path of length {len(path)} ({[p.type for p in path]})")
            return (False,2)
        
    # Criteria 3 (goto targets match reversed label order)
    goto_order = []
    for goto in gotos:
        target = goto['target']
        if not goto_order:
            goto_order.append(target)
        elif target != goto_order[-1]:
            goto_order.append(target)
    label_order = [label['name'] for label in labels]
    if goto_order != list(reversed(label_order)):
        if debug:
            print(f"Criteria 3 not met: Goto targets {goto_order} do not match reversed label order {list(reversed(label_order))}")
        return (False,3)
    
    # Criteria 4 (Only common ancestor between gotos that go to different labels is the function declaration)
    allowed_types = {'function_definition', 'translation_unit', 'compound_statement'}

    for i in range(len(gotos)):
        for j in range(i + 1, len(gotos)):
            g_i = gotos[i]
            g_j = gotos[j]
            if g_i['target'] != g_j['target']:
                common = set(g_i['path']) & set(g_j['path'])
                illegal = [a for a in common if a.type not in allowed_types]
                # A compound_statement is only allowed if its parent is a function_definition.
                for a in common:
                    if a.type == "compound_statement":
                        if not (a.parent and a.parent.type == "function_definition"):
                            illegal.append(a)

                if illegal:
                    # Find the deepest illegal one for the error message
                    lca = illegal[0] 
                    if debug:
                        print(f"Criteria 4 Fail: Gotos '{g_i['target']}' and '{g_j['target']}' share '{lca.type}'")
                    return (False,4)
    
    # Criteria 5 (last goto is before first label)
    last_goto_index = max(g['index'] for g in gotos)
    first_label_index = min(l['index'] for l in labels)
    if last_goto_index > first_label_index:
        if debug:
            print(f"Criteria 5 not met: Last goto index {last_goto_index} is after first label index {first_label_index}")
        return (False,5)
    if debug:
        print("All criteria met")
    return (True,0)

def check_continue(ast):
    def has_continue(node):
        if node.type == "continue_statement":
            return True
        for child in node.children:
            if has_continue(child):
                return True
        return False
    
    return has_continue(ast.root)

def check_switch(ast):
    def has_switch(node):
        if node.type == "switch_statement":
            return True
        for child in node.children:
            if has_switch(child):
                return True
        return False
    
    return has_switch(ast.root)

def check_function_definition_inside_function_definition(ast):
    def walk_tree(node, inside_function=False):
        if node.type == "function_definition":
            if inside_function:
                return True
            inside_function = True
        for child in node.children:
            if walk_tree(child, inside_function):
                return True
                
        return False
    
    return walk_tree(ast.root)

def check_error_node(ast):
    def has_error(node):
        if node.type is None:
            return False
        if node.type == "ERROR":
            return True
        for child in node.children:
            if has_error(child):
                return True
        return False
    
    return has_error(ast.root)