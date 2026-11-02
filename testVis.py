import os
import sys
import copy
import tempfile
import streamlit as st
from streamlit_ace import st_ace
import graphviz
import clang.cindex
from clang.cindex import Index

try:
    from code_editor import code_editor
    HAS_CODE_EDITOR = True
except ImportError:
    HAS_CODE_EDITOR = False

sys.path.insert(0, os.path.abspath("."))

from automata.utils import compile_to_gkat, check_equiv
from automata.parser import AstToCfgkatCompiler
from transformation.custom_AST import CustomAST, FunctionDef, Seq
from transformation.criteria import check_function_criteria
from transformation.transform import transform
from automata.CFGKAT import pprint

sys.setrecursionlimit(10000)

st.set_page_config(layout="wide", page_title="CF-GKAT Translation Validator")

st.title("CF-GKAT Translation Validator")

DEFAULT_CODE_A = """int driver_init(int err) {
    if (err)
        goto out_free;
    alloc_buffer();
    process();
    free_buffer();
    return 0;
out_free:
    return -1;
}"""

if "code_a" not in st.session_state:
    st.session_state["code_a"] = DEFAULT_CODE_A
if "code_b" not in st.session_state:
    st.session_state["code_b"] = ""

def parse_c_string_to_ast(c_code_str: str) -> CustomAST:
    """
    Parses a C source string into CustomAST.
    Raises ValueError with formatted Clang diagnostics if syntax parsing fails.
    """
    with tempfile.NamedTemporaryFile(suffix=".c", mode="w", delete=False) as tmp:
        tmp.write(c_code_str)
        tmp_path = tmp.name

    try:
        # Check diagnostics explicitly using clang to capture parse failures
        abs_path = os.path.abspath(tmp_path)
        tu = Index.create().parse(abs_path, args=["-std=gnu11"])
        
        syntax_errors = [
            f"Line {d.location.line}, Col {d.location.column}: {d.spelling}"
            for d in tu.diagnostics
            if d.severity >= clang.cindex.Diagnostic.Error
            and "file not found" not in d.spelling
        ]
        
        if syntax_errors:
            err_details = "\n".join(syntax_errors)
            raise ValueError(f"Clang syntax error(s) encountered:\n{err_details}")

        # CustomAST.build_from_c returns (ast, flags)
        build_res = CustomAST.build_from_c(tmp_path)
        if isinstance(build_res, tuple):
            ast, flags = build_res
            if flags.get("has_syntax_error") or ast is None:
                raise ValueError("Clang rejected source due to severe syntax/grammar errors.")
        else:
            ast = build_res

        if not ast or not ast.root:
            raise ValueError("Clang generated an empty AST. Ensure valid C function syntax is used.")

    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    return ast

def extract_first_function(ast: CustomAST) -> FunctionDef:
    if not ast or not ast.root:
        return None
    stmts = ast.root.statements if isinstance(ast.root, Seq) else [ast.root]
    funcs = [s for s in stmts if isinstance(s, FunctionDef)]
    return funcs[0] if funcs else None

def render_gkat_graphviz(gkat_aut, name="Automaton"):
    dot = graphviz.Digraph(name=name)
    dot.attr(rankdir="LR")
    dot.attr("node", shape="circle", fontsize="10", fontname="Courier")
    dot.attr("edge", fontsize="9", fontname="Courier")

    start_node = getattr(gkat_aut, "start", None)
    trans_map = getattr(gkat_aut, "trans_map", {})

    # Collect all states referenced as sources or targets
    all_states = set(trans_map.keys())
    if start_node is not None:
        all_states.add(start_node)

    for src, transitions in trans_map.items():
        if isinstance(transitions, list):
            for item in transitions:
                if isinstance(item, (tuple, list)) and len(item) == 2:
                    _, tgt = item
                    all_states.add(tgt)
                elif isinstance(item, (tuple, list)) and len(item) == 3:
                    _, _, tgt = item
                    all_states.add(tgt)

    # Render nodes
    for s in all_states:
        s_str = str(s)
        # In GKAT, terminal accept is typically state 1 (or '1' / 'accept' / 'halt')
        is_final = (s == 1 or s_str in ("1", "accept", "halt", "true"))
        is_start = (s == start_node)

        shape = "doublecircle" if is_final else "circle"
        color = "green" if is_start else ("blue" if is_final else "black")
        dot.node(s_str, s_str, shape=shape, color=color)

    # Render transitions
    for src, transitions in trans_map.items():
        src_str = str(src)
        if isinstance(transitions, list):
            for item in transitions:
                if isinstance(item, (tuple, list)) and len(item) == 2:
                    lbl, tgt = item
                    dot.edge(src_str, str(tgt), label=str(lbl))
                elif isinstance(item, (tuple, list)) and len(item) == 3:
                    src_val, lbl, tgt = item
                    dot.edge(str(src_val), str(tgt), label=str(lbl))
                else:
                    dot.edge(src_str, str(item))
        elif isinstance(transitions, dict):
            for lbl, tgt in transitions.items():
                dot.edge(src_str, str(tgt), label=str(lbl))

    return dot

# --- CODE EDITORS ---
col_left, col_right = st.columns(2)

with col_left:
    st.subheader("Program A")
    code_a = st_ace(
        value=st.session_state["code_a"],
        language="c_cpp",
        theme="monokai",
        keybinding="vscode",
        font_size=14,
        tab_size=4,
        height=320,
        key="ace_editor_a"
    )
    st.session_state["code_a"] = code_a

if "editor_b_version" not in st.session_state:
    st.session_state["editor_b_version"] = 0

with col_right:
    st.subheader("Program B")
    code_b = st_ace(
        value=st.session_state["code_b"],
        language="c_cpp",
        theme="monokai",
        keybinding="vscode",
        font_size=14,
        tab_size=4,
        height=320,
        key=f"ace_editor_b_{st.session_state['editor_b_version']}"
    )
    st.session_state["code_b"] = code_b
    if st.button("Replace goto with try/catch in Program A"):
        try:
            ast_temp = parse_c_string_to_ast(code_a)
            func_temp = extract_first_function(ast_temp)
            if not func_temp:
                st.error("No valid function found in Program A to transform.")
            else:
                passed, crit_code = check_function_criteria(func_temp, debug=False)
                if not passed:
                    st.error(f"Cannot transform: Program A fails criterion C{crit_code}.")
                else:
                    wrapped_ast = CustomAST(copy.deepcopy(func_temp))
                    transformed_ast = transform(wrapped_ast)
                    new_code = transformed_ast.to_code()
                    
                    st.session_state["code_b"] = new_code
                    st.session_state["editor_b_version"] += 1
                    st.rerun()
        except ValueError as ve:
            st.error(f"Parser Error: {ve}")
        except Exception as e:
            st.error(f"Transformation failed: {e}")

# --- COMPARISON ---
if st.button("Compare Programs", type="primary"):
    if not code_b.strip():
        st.error("Program B is empty.")
        st.stop()

    try:
        # 1. Parse Program A
        try:
            ast_a = parse_c_string_to_ast(code_a)
        except ValueError as err:
            st.error(f"Failed to parse Program A:\n{err}")
            st.stop()

        func_a = extract_first_function(ast_a)
        if not func_a:
            st.error("No function definition found in Program A.")
            st.stop()

        # 2. Build AST for Program B
        if "try" in code_b:
            ast_b = transform(CustomAST(copy.deepcopy(func_a)))
        else:
            try:
                ast_b = parse_c_string_to_ast(code_b)
            except ValueError as err:
                st.error(f"Failed to parse Program B:\n{err}")
                st.stop()

            func_b = extract_first_function(ast_b)
            if not func_b:
                st.error("Could not parse function in Program B.")
                st.stop()
            ast_b = CustomAST(copy.deepcopy(func_b))

        # 3. Blind ASTs
        ast_a_blinded = CustomAST(copy.deepcopy(func_a)).blind()
        ast_b_blinded = ast_b.blind()

        # 4. Compile to CF-GKAT
        compiler = AstToCfgkatCompiler()
        expr_a = compiler.compile(ast_a_blinded)
        expr_b = compiler.compile(ast_b_blinded)

        # 5. Build Automata & Check Equivalence
        gkat_aut_a = compile_to_gkat(expr_a)
        gkat_aut_b = compile_to_gkat(expr_b)

        is_equiv = check_equiv(gkat_aut_a, gkat_aut_b)

        st.divider()
        if is_equiv:
            st.success("EQUIVALENT")
        else:
            st.error("NOT EQUIVALENT")

        st.divider()
        st.subheader("Blinded Code")
        blind_col1, blind_col2 = st.columns(2)
        with blind_col1:
            st.markdown("**Blinded Program A:**")
            st.code(ast_a_blinded.to_code(), language="c")
        with blind_col2:
            st.markdown("**Blinded Program B:**")
            st.code(ast_b_blinded.to_code(), language="c")

        st.divider()
        st.subheader("CF-GKAT Expressions")
        exp_col1, exp_col2 = st.columns(2)
        with exp_col1:
            st.markdown("**Expression A:**")
            st.code(pprint(expr_a), language="python")
        with exp_col2:
            st.markdown("**Expression B:**")
            st.code(pprint(expr_b), language="python")

        st.divider()
        st.subheader("Automata")
        g_col1, g_col2 = st.columns(2)
        with g_col1:
            st.markdown("**Automaton A**")
            chart_a = render_gkat_graphviz(gkat_aut_a, "Automaton_A")
            st.graphviz_chart(chart_a)
        with g_col2:
            st.markdown("**Automaton B**")
            chart_b = render_gkat_graphviz(gkat_aut_b, "Automaton_B")
            st.graphviz_chart(chart_b)

    except Exception as e:
        st.error(f"Error: {e}")
        st.exception(e)