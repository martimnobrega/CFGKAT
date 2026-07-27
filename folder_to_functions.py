from transformation.my_ast import MyAst, Node
from transformation.criteria import check_criteria, check_continue, check_switch, check_function_definition_inside_function_definition, check_error_node
import os
import sys
sys.setrecursionlimit(10000)

def get_function_name(node):
    if node.type == "function_declarator":
        for child in node.children:
            if child.type == "identifier":
                return child.text

    for child in node.children:
        if child.type == "compound_statement":
            continue
            
        result = get_function_name(child)

        if result is not None and result != "unknown_function":
            return result
            
    return "unknown_function"

TOT_FUNCTIONS = 0
CLEAN_FUNCTIONS = 0

SWITCH_COUNT = 0
NO_GOTO_COUNT = 0
CONTINUE_COUNT = 0
CRITERIA_FAIL_COUNT = 0
OTHER_FAIL_COUNT = 0

def process_function(func_node, output_folder, file_name, debug=False):
    func_name = get_function_name(func_node)    
    ast = MyAst(func_node)
    #put a translation unit node as root, with the function as its child, to make sure the AST is well formed
    ast.root = Node("translation_unit")
    ast.root.children = [func_node]
    if debug:
        print(f"Processing function: {func_name} from file: {output_folder}")

    passed = True

    global SWITCH_COUNT, CONTINUE_COUNT, CRITERIA_FAIL_COUNT, OTHER_FAIL_COUNT, NO_GOTO_COUNT
    has_switch = check_switch(ast)
    if has_switch:
        passed = False
        SWITCH_COUNT += 1
    
    criteria_result = check_criteria(ast)
    if not criteria_result[0]:
        passed = False
        CRITERIA_FAIL_COUNT += 1
        if criteria_result[1] == 1:
            NO_GOTO_COUNT += 1
    
    has_continue = check_continue(ast)
    if has_continue:
        passed = False
        CONTINUE_COUNT += 1

    #Some macros are considered function definitions by tree-sitter, so we filter them out by checking if there is a function definition inside a function definition
    has_function_definition_inside_function_definition = check_function_definition_inside_function_definition(ast)
    if has_function_definition_inside_function_definition:
        passed = False
        OTHER_FAIL_COUNT += 1

    has_error_node = check_error_node(ast)
    if has_error_node or func_node.type == "ERROR":
        passed = False
        OTHER_FAIL_COUNT += 1

    global CLEAN_FUNCTIONS
    if not passed:
        return
    with open(os.path.join(output_folder, f"{file_name}_{func_name}.cpp"), 'w') as f:
        f.write(ast.to_code())
    CLEAN_FUNCTIONS += 1

def process_file_ast(ast, output_folder, file_name):
    global TOT_FUNCTIONS
    for child in ast.children:
        if child.type == "function_definition":
            TOT_FUNCTIONS += 1
            process_function(child, output_folder, file_name)
        else:
            process_file_ast(child, output_folder, file_name)

def process_folder(path, output_folder):
    c_files = []
    for root, dirs, files in os.walk(path):
        for file in files:
            if file.endswith(".c"):
                c_files.append(os.path.join(root, file))
    print(f"Found {len(c_files)} .c files in folder '{path}'")

    n_files = len(c_files)

    for i,c_file in enumerate(c_files):
        if i % 100 == 0:
            print(f"Processing file {i}/{n_files}")
        with open(c_file, 'r', errors='ignore') as f:
            code = f.read()
        ast = MyAst()
        ast.build_from_c_code(code)
        file_name = os.path.basename(c_file)
        file_name = file_name[:-2]
        process_file_ast(ast.root, output_folder, file_name)


#Split the functions in a folder of C code files into separate files, filtering out functions that do not meet the criteria
if __name__ == "__main__":
    if len(sys.argv) == 3:
        folder_path = sys.argv[1]
        output_folder = sys.argv[2]

        os.makedirs(output_folder, exist_ok=True)
        process_folder(folder_path, output_folder)

        print(f"Total functions processed: {TOT_FUNCTIONS}")
        print(f"Clean functions: {CLEAN_FUNCTIONS}")
        print(f"Functions with switch statements: {SWITCH_COUNT}")
        print(f"Functions with continue statements: {CONTINUE_COUNT}")
        print(f"Functions failing criteria: {CRITERIA_FAIL_COUNT}")
        print(f"Functions with no gotos or labels: {NO_GOTO_COUNT}")
        print(f"Functions with other issues: {OTHER_FAIL_COUNT}")
    else:
        print("Usage: python folder_to_functions.py <input_folder> <output_folder>")

    