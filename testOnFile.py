from my_ast import MyAst
from transform import transform

if __name__ == "__main__":
    #open file
    code = ""
    with open("linux_functions/3w-9xxx_twa_chrdev_open.cpp", 'r') as f:
        code = f.read()

    ast = MyAst()
    ast.build_from_c_code(code)

    transform(ast)

    #output transformed code to file
    with open("transformed_code.cpp", "w") as f:
        f.write(ast.to_code())