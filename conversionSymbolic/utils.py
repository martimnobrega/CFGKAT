from typing import Any
from conversionSymbolic.GKAT import GKATAutomaton, check_bisim, To, Accept, convert_to_z3
from conversionSymbolic.CFGKAT import thomp_contr, StateGenerator
from collections import defaultdict
from z3 import simplify, Or, is_expr

def compile_to_gkat(cf_expression: Any) -> GKATAutomaton:
    sg = StateGenerator()
    
    cf_automaton_p_start = thomp_contr(
        exp=cf_expression,
        state_gen=sg
    )
    
    gkat_instance = cf_automaton_p_start.to_gkat_automaton()
    return gkat_instance

def optimize_automaton_paths(gkat_aut: GKATAutomaton) -> GKATAutomaton:
    new_trans_map = {}
    
    for state, paths in gkat_aut.trans_map.items():
        grouped = defaultdict(list)
        for guard, res in paths:
            if isinstance(res, (Accept, To)):
                grouped[res].append(convert_to_z3(guard, {}))
                
        optimized_paths = []
        for res, z3_guards in grouped.items():
            merged_z3 = Or(z3_guards) if len(z3_guards) > 1 else z3_guards[0]
            
            if is_expr(merged_z3):
                merged_z3 = simplify(merged_z3)
                
            optimized_paths.append((merged_z3, res))
            
        new_trans_map[state] = optimized_paths or paths
        
    gkat_aut.trans_map = new_trans_map
    return gkat_aut

def check_equiv(automaton1: GKATAutomaton, automaton2: GKATAutomaton) -> bool:
    opt_aut1 = optimize_automaton_paths(automaton1)
    opt_aut2 = optimize_automaton_paths(automaton2)
    return check_bisim(opt_aut1, opt_aut2)