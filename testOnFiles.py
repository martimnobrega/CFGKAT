import os
from conversionSymbolic.utils import compile_to_gkat, check_equiv
from conversionSymbolic.parser import AstToCfgkatCompiler
from my_ast import MyAst
from transform import transform

if __name__ == "__main__":
    folder = "linux_functions"
    n = 0
    trues = 0
    for filename in os.listdir(folder):
        n += 1
        code = ""
        with open(os.path.join(folder, filename), 'r') as f:
            code = f.read()
        
        ast = MyAst()
        ast.build_from_c_code(code)
        ast2 = MyAst()
        ast2.build_from_c_code(code)
        try:
            transform(ast2)
        except Exception as e:
            print(f"Error occurred while transforming AST for file {filename}: {e}")
            continue
        ast.blind()
        ast2.blind()

        compiler = AstToCfgkatCompiler()
        expr1 = compiler.compile_node(ast.root)
        expr2 = compiler.compile_node(ast2.root)
        gkat_aut1 = compile_to_gkat(expr1)
        gkat_aut2 = compile_to_gkat(expr2)
        are_equivalent = check_equiv(gkat_aut1, gkat_aut2)
        if are_equivalent:
            trues += 1
        else:
            print(f"Equivalence check failed for file {filename}.")
        if n % 100 == 0:
            print(f"Processed {n}/{len(os.listdir(folder))} files. Current equivalence count: {trues}/{n}")
    print(f"Final equivalence count: {trues}/{n}")