from dataclasses import dataclass
from typing import Any, Dict, List, Tuple, Set, Optional
from z3 import Solver, Bool, And, Or, Not, sat, is_expr

class UnionFindNode:
    def __init__(self, id_val: int):
        self.id = id_val
        self.parent: 'UnionFindNode' = self
        self.rank: int = 0

    def find(self) -> 'UnionFindNode':
        if self.parent != self:
            self.parent = self.parent.find()  # Path compression
        return self.parent

    def union(self, other: 'UnionFindNode') -> bool:
        root1 = self.find()
        root2 = other.find()
        if root1 == root2:
            return False
        
        if root1.rank < root2.rank:
            root1.parent = root2
        elif root1.rank > root2.rank:
            root2.parent = root1
        else:
            root2.parent = root1
            root1.rank += 1
        return True

    def is_equivalent_to(self, other: Optional['UnionFindNode']) -> bool:
        if other is None:
            return False
        return self.find() == other.find()

class Variant: 
    pass

@dataclass(frozen=True)
class Accept(Variant): 
    pass

@dataclass(frozen=True)
class To(Variant):
    state: int
    pact: Any

class GKATAutomaton:
    def __init__(self, p_bools: Set[str], trans_map: Dict[int, List[Tuple[Any, Any]]], start: int = 2):
        self.p_bools: Set[str] = p_bools
        self.start: int = start
        self.trans_map: Dict[int, List[Tuple[Any, Any]]] = trans_map

    def pprint(self) -> str:
        lines = []
        clean_bools = [f"pbool({b[1:] if b.startswith('b') else b})" for b in sorted(list(self.p_bools))]
        lines.append(f"p_bools: {','.join(clean_bools)}")
        
        clean_states = [f"s{s}" for s in self.trans_map.keys()]
        lines.append(f"states: {','.join(clean_states)}")
        
        lines.append("p_start:")
        lines.append(f"  true -----> to s{self.start}, 0")

        lines.append("trans_map:")
        for s in self.trans_map.keys():
            # Group paths by target representation to leverage Z3 coalescing logic
            grouped_targets = {}
            for guard, res in self.trans_map.get(s, []):
                if isinstance(res, Accept):
                    res_str = "Returns"
                elif isinstance(res, To):
                    act_name = getattr(res.pact, 'name', str(res.pact))
                    clean_act = act_name[1:] if act_name.startswith('p') else act_name
                    res_str = f"to s{res.state}, 0" if clean_act == "0" else f"to s{res.state}, pact({clean_act})"
                else:
                    continue
                
                z3_expr = convert_to_z3(guard, {})
                grouped_targets.setdefault(res_str, []).append(z3_expr)
            
            for res_str, z3_guards in grouped_targets.items():
                coalesced = Or(z3_guards) if len(z3_guards) > 1 else z3_guards[0]
                if str(coalesced) == "False":
                    continue
                lines.append(f"  s{s} IF {coalesced} -----> {res_str}")
                
        return "\n".join(lines)

#Bisimulation
def convert_to_z3(guard, z3_vars: Dict[str, Any]) -> Any:
    from conversionSymbolic.CFGKAT import OneNode, ZeroNode, PBoolNode, NotNode, AndNode, OrNode

    if is_expr(guard) or isinstance(guard, bool): return guard
    if isinstance(guard, OneNode): return True
    if isinstance(guard, ZeroNode): return False
    if isinstance(guard, PBoolNode):
        if guard.bexp not in z3_vars:
            z3_vars[guard.bexp] = Bool(guard.bexp)
        return z3_vars[guard.bexp]
    if isinstance(guard, NotNode): return Not(convert_to_z3(guard.eb, z3_vars))
    if isinstance(guard, AndNode): return And(convert_to_z3(guard.eb1, z3_vars), convert_to_z3(guard.eb2, z3_vars))
    if isinstance(guard, OrNode): return Or(convert_to_z3(guard.eb1, z3_vars), convert_to_z3(guard.eb2, z3_vars))
    return True

def check_res(s1: int, a1: GKATAutomaton, s2: int, a2: GKATAutomaton, z3_vars: Dict[str, Any]) -> Optional[List[Tuple[int, int]]]:
    paths1 = a1.trans_map.get(s1, [])
    paths2 = a2.trans_map.get(s2, [])
    
    to_check: List[Tuple[int, int]] = []
    
    for g1, res1 in paths1:
        for g2, res2 in paths2:
            solver = Solver()
            z3_g1 = convert_to_z3(g1, z3_vars)
            z3_g2 = convert_to_z3(g2, z3_vars)
            solver.add(And(z3_g1, z3_g2))
            
            if solver.check() == sat:
                if isinstance(res1, Accept) and isinstance(res2, Accept):
                    continue
                elif isinstance(res1, To) and isinstance(res2, To):
                    if res1.pact == res2.pact:
                        if (res1.state, res2.state) not in to_check:
                            to_check.append((res1.state, res2.state))
                    else:
                        return None
                else:
                    return None

    solver = Solver()
    z3_paths1 = Or([convert_to_z3(g, z3_vars) for g, _ in paths1]) if paths1 else False
    z3_paths2 = Or([convert_to_z3(g, z3_vars) for g, _ in paths2]) if paths2 else False
    
    solver.add(Or(And(z3_paths1, Not(z3_paths2)), And(z3_paths2, Not(z3_paths1))))
    if solver.check() == sat:
        return None
        
    return to_check

def check_bisim(a1: GKATAutomaton, a2: GKATAutomaton) -> bool:
    states1 = set(a1.trans_map.keys())
    states2 = set(a2.trans_map.keys())

    to_elem1 = {s: UnionFindNode(idx) for idx, s in enumerate(states1)}
    to_elem2 = {s: UnionFindNode(idx + len(states1)) for idx, s in enumerate(states2)}

    todo_queue = [(a1.start, a2.start)]
    shared_z3_vars = {}

    while todo_queue:
        s1, s2 = todo_queue.pop(0)
        
        node1 = to_elem1.get(s1)
        node2 = to_elem2.get(s2)

        if node1 is None and node2 is None:
            continue
        if node1 is None or node2 is None:
            return False
        if node1.is_equivalent_to(node2):
            continue

        to_check = check_res(s1, a1, s2, a2, shared_z3_vars)
        if to_check is None:
            return False
            
        node1.union(node2)
        
        for next_s1, next_s2 in to_check:
            n1 = to_elem1.get(next_s1)
            n2 = to_elem2.get(next_s2)
            if n1 is None or not n1.is_equivalent_to(n2):
                todo_queue.append((next_s1, next_s2))
                
    return True