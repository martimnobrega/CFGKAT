from conversionSymbolic.utils import compile_to_gkat, check_equiv
from conversionSymbolic.parser import AstToCfgkatCompiler
from my_ast import MyAst

if __name__ == "__main__":
    code = ""
    code2 = ""
    file = "t.c"
    file2 = "t2.c"
    with open(file, 'r') as f:
        code = f.read()
    with open(file2, 'r') as f:
        code2 = f.read()
        
    ast = MyAst()
    ast.build_from_c_code(code)

    ast2 = MyAst()
    ast2.build_from_c_code(code2)

    ast.blind()
    ast2.blind()

    compiler = AstToCfgkatCompiler()
    expr1 = compiler.compile_node(ast.root)
    expr2 = compiler.compile_node(ast2.root)

    print(f"Expression 1: {expr1}")
    print(f"Expression 2: {expr2}")

    gkat_aut1 = compile_to_gkat(expr1)
    gkat_aut2 = compile_to_gkat(expr2)

    # --- Print Automaton 1 ---
    print("AUTOMATON 1:")
    print(gkat_aut1.pprint())
    print("\n")

    # --- Print Automaton 2 ---
    print("AUTOMATON 2:")
    print(gkat_aut2.pprint())
    print("\n")

    print("Checking Equivalence of the Two Automata...")
    are_equivalent = check_equiv(gkat_aut1, gkat_aut2)
    print(f"Equivalence Result: {str(are_equivalent).lower()}")