from transformation.my_ast import MyAst
from transformation.transform import transform
import sys

#Transform a file with goto and label to a file with try catch
if __name__ == "__main__":
    if len(sys.argv) == 3:
        code = ""
        file = sys.argv[1]
        
        output_file = sys.argv[2]
        with open(file, 'r') as f:
            code = f.read()

        ast = MyAst()
        ast.build_from_c_code(code)

        transform(ast)
        
        with open(output_file, 'w') as f:
            f.write(ast.to_code())
    else:
        print("Usage: python transformFile.py <input_file> <output_file>")