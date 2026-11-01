import os
import sys
import copy
import tempfile
import streamlit as st
from streamlit_ace import st_ace
import graphviz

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
    with tempfile.NamedTemporaryFile(suffix=".c", mode="w", delete=False) as tmp:
        tmp.write(c_code_str)
        tmp_path = tmp.name
    try:
        ast = CustomAST.build_from_c(tmp_path)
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
    if hasattr(gkat_aut, "to_dot") and callable(gkat_aut.to_dot):
        return graphviz.Source(gkat_aut.to_dot())
    if hasattr(gkat_aut, "dot"):
        return graphviz.Source(str(gkat_aut.dot))

    dot = graphviz.Digraph(name=name)
    dot.attr(rankdir="LR")
    dot.attr("node", shape="circle", fontsize="10", fontname="Courier")
    dot.attr("edge", fontsize="9", fontname="Courier")

    states = getattr(gkat_aut, "states", getattr(gkat_aut, "nodes", []))
    start_node = getattr(gkat_aut, "start", getattr(gkat_aut, "initial_state", None))
    final_nodes = getattr(gkat_aut, "finals", getattr(gkat_aut, "accepting_states", []))

    for s in states:
        s_str = str(s)
        is_start = (s == start_node)
        is_final = (s in final_nodes)
        shape = "doublecircle" if is_final else "circle"
        color = "green" if is_start else "black"
        dot.node(s_str, s_str, shape=shape, color=color)

    transitions = getattr(gkat_aut, "transitions", getattr(gkat_aut, "edges", None))
    if transitions:
        if isinstance(transitions, dict):
            for key, targets in transitions.items():
                if isinstance(key, tuple) and len(key) == 2:
                    src, guard = key
                    tgt_list = targets if isinstance(targets, (list, set)) else [targets]
                    for tgt in tgt_list:
                        dot.edge(str(src), str(tgt), label=str(guard))
                else:
                    src = key
                    tgt_list = targets if isinstance(targets, (list, set)) else [targets]
                    for tgt in tgt_list:
                        dot.edge(str(src), str(tgt))
        elif isinstance(transitions, (list, set)):
            for tr in transitions:
                if len(tr) == 3:
                    src, dst, lbl = tr
                    dot.edge(str(src), str(dst), label=str(lbl))
                elif len(tr) == 2:
                    src, dst = tr
                    dot.edge(str(src), str(dst))

    return dot

# --- CODE EDITORS ---
col_left, col_right = st.columns(2)

with col_left:
    st.subheader("Program A")
    code_a = st_ace(
        value=st.session_state["code_a"],
        language="c_cpp",
        theme="monokai",           # or "tomorrow_night_eighties", "dracula", "github"
        keybinding="vscode",
        font_size=14,
        tab_size=4,
        height=320,
        key="ace_editor_a"
    )
    # Keep session state updated with edits
    st.session_state["code_a"] = code_a

# Initialize editor version if not present
if "editor_b_version" not in st.session_state:
    st.session_state["editor_b_version"] = 0

with col_right:
    st.subheader("Program B")
    # Use a versioned key so Ace re-renders whenever transform is clicked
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
                # 1. Gate transformation behind criteria check
                passed, crit_code = check_function_criteria(func_temp, debug=False)
                if not passed:
                    st.error(f"Cannot transform: Program A fails criterion C{crit_code}.")
                else:
                    # 2. Only transform if criteria pass
                    wrapped_ast = CustomAST(copy.deepcopy(func_temp))
                    transformed_ast = transform(wrapped_ast)
                    new_code = transformed_ast.to_code()
                    
                    st.session_state["code_b"] = new_code
                    st.session_state["editor_b_version"] += 1
                    st.rerun()
        except Exception as e:
            st.error(f"Transformation failed: {e}")


# --- COMPARISON ---
if st.button("Compare Programs", type="primary"):
    if not code_b.strip():
        st.error("Program B is empty.")
        st.stop()

    try:
        # 1. Parse Program A
        ast_a = parse_c_string_to_ast(code_a)
        func_a = extract_first_function(ast_a)
        if not func_a:
            st.error("No function definition found in Program A.")
            st.stop()

        # 2. Build AST for Program B
        if "try" in code_b:
            ast_b = transform(CustomAST(copy.deepcopy(func_a)))
        else:
            ast_b = parse_c_string_to_ast(code_b)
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