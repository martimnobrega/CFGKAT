from transformation.my_ast import Node

def find_next_goto(node, seen_gotos=None):
    if node.type == "goto_statement" and (seen_gotos is None or node.children[1].text not in seen_gotos):
        return node
    for child in node.children:
        result = find_next_goto(child, seen_gotos)
        if result:
            return result
    return None

def add_tries_and_catches(node):
    seen_gotos = set()
    active_container = None 
    
    current = find_next_goto(node, seen_gotos)
    while current is not None:
        goto_target = current.children[1].text
        seen_gotos.add(goto_target)
        
        if active_container is None:
            temp = current
            while temp.parent:
                if temp.parent.type == "compound_statement" and \
                   temp.parent.parent and temp.parent.parent.type == "function_definition":
                    active_container = temp.parent
                    break
                temp = temp.parent
        
        while current and current.parent != active_container:
            current = current.parent
            
        if not current:
            active_container = None
            seen_gotos.remove(goto_target)
            continue

        idxl = active_container.children.index(current)
        
        idxr = -1
        for i, child in enumerate(active_container.children):
            if child.type == "labeled_statement" and child.children[0].text == goto_target:
                idxr = i
                break
        
        if idxr == -1: continue 

        try_stmt_node = Node("try_statement", parent=active_container)
        try_stmt_node.children.append(Node("try", text="try", parent=try_stmt_node))
        
        new_try_body = Node("compound_statement", parent=try_stmt_node)
        new_try_body.children.append(Node("{", text="{", parent=new_try_body))
        
        for i in range(idxl, idxr):
            child = active_container.children[i]
            child.parent = new_try_body
            new_try_body.children.append(child)
            
        ghost_throw = Node("throw_statement", parent=new_try_body)
        ghost_throw.children.extend([
            Node("throw", text="throw", parent=ghost_throw), 
            Node(";", text=";", parent=ghost_throw)
        ])
        new_try_body.children.append(ghost_throw)
        new_try_body.children.append(Node("}", text="}", parent=new_try_body))
        try_stmt_node.children.append(new_try_body)

        catch_stmt_node = Node("catch_statement", parent=active_container)
        catch_stmt_node.children.append(Node("catch", text="catch(...)", parent=catch_stmt_node))
        
        catch_body = Node("compound_statement", parent=catch_stmt_node)
        catch_body.children.append(Node("{", text="{", parent=catch_body))
        
        label_node = active_container.children[idxr]
        for j in range(2, len(label_node.children)):
            label_content = label_node.children[j]
            label_content.parent = catch_body
            catch_body.children.append(label_content)
            
        for i in range(idxr + 1, len(active_container.children)):
            child = active_container.children[i]
            child.parent = catch_body
            catch_body.children.append(child)
            
        catch_body.children.append(Node("}", text="}", parent=catch_body))
        catch_stmt_node.children.append(catch_body)

        del active_container.children[idxl:]
        active_container.children.append(try_stmt_node)
        active_container.children.append(catch_stmt_node)
        
        active_container = new_try_body
        current = find_next_goto(node, seen_gotos)

def replace_gotos_with_throws(node):
    if node.type == "goto_statement":
        node.type = "throw_statement"
        child1 = Node("throw", text="throw", parent=node)
        child2 = Node(";", text=";", parent=node)
        node.children = [child1, child2]
    for child in node.children:
        replace_gotos_with_throws(child)

def transform(ast):
    # Step 1: add a try at function level before each goto
    add_tries_and_catches(ast.root)
    # Step 2: replace gotos with throws
    replace_gotos_with_throws(ast.root)
