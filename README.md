This repository contains the code and experiments for my Master's thesis. It provides an automated tool for transforming C control flow (`goto` statements and labels) into structured C++ exception-handling primitives (`try/catch`). 

**Thesis Paper:** You can read the full PDF of my thesis directly in this repo: [`Master_Thesis.pdf`](./Master_Thesis.pdf).

## How the Code is Organized

The project is split into core algebraic logic, transformation rules, and benchmark scripts:

* **`automata/`** — Everything related to the underlying theory. Contains the parsing and representation of CFGKAT and GKAT expressions, state automata, and equivalence checking (`CFGKAT.py`, `GKAT.py`, `parser.py`, `utils.py`).
* **`transformation/`** — The AST logic. Builds custom AST representations (`my_ast.py`), applies structural criteria (`criteria.py`), and executes the actual code transformations (`transform.py`).
* **`transform_file.py`** — The main script to run on a single file. Takes a file with `goto`/`label` patterns and outputs a clean file using `try/catch`.
* **`transform_folder_and_compare.py`** — Batch transforms every C file in a directory and verifies that the resulting AST matches the semantics of the original.
* **`test_on_large_file.py`** — Benchmarking script. Generates synthetic code to test transformation speed and memory usage as file sizes grow.
* **`get_from_github.py` & `folder_to_functions.py`** — Helper tools to clone external repositories and break down source files into individual functions for testing.

### Requirements
* **Python:** 3.14.2 (tested and developed on this version)
* **Dependencies:** Run `pip install -r requirements.txt`

### Basic Usage
To transform a single C file containing `goto` statements:

```bash
python transform_file.py --input path/to/legacy_file.c --output path/to/transformed_file.c