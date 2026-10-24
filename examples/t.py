import clang.cindex
from clang.cindex import CursorKind, Index, TranslationUnit
import os

file = "/workspace/linux/drivers/amba/bus.c"
abs_path = os.path.abspath(file)
index = Index.create()
tu = index.parse(abs_path, args=["-std=gnu11"])

#print the AST
def print_ast(node, indent=0):
    #only print nodes that are defined in the source file (not in included headers)
    if node.location.file and node.location.file.name != abs_path:
        return
    print("  " * indent + f"{node.kind} {node.spelling} {node.displayname} {node.location.file.name if node.location.file else None}")
    for child in node.get_children():
        print_ast(child, indent + 1)

print_ast(tu.cursor)