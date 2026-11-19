from dataclasses import dataclass
from typing import Any, Callable, List, Tuple, Set, Dict
from automata.GKAT import GKATAutomaton, Accept as GKATAccept, To as GKATTo

#program expressions
class Exp: 
    pass
    
class BExp: 
    pass

@dataclass(frozen=True)
class Test(Exp): 
    bexp: Any

@dataclass(frozen=True)
class Action(Exp): 
    pact: Any

@dataclass(frozen=True)
class Seq(Exp): 
    e1: Exp
    e2: Exp

@dataclass(frozen=True)
class If(Exp): 
    cond: Any
    e1: Exp
    e2: Exp

@dataclass(frozen=True)
class While(Exp): 
    cond: Any
    body: Exp

@dataclass(frozen=True)
class Try(Exp): 
    body: Exp
    handler: Exp

@dataclass(frozen=True)
class Switch(Exp): 
    cases: List[Tuple[BExp, Exp]]
    default: Exp

@dataclass(frozen=True)
class Goto(Exp): 
    label: str

@dataclass(frozen=True)
class Label(Exp): 
    name: str

class Break(Exp): pass
class Return(Exp): pass
class Throw(Exp): pass
class Continue(Exp): pass

#boolean algebra stuff

class ZeroNode(BExp): pass
class OneNode(BExp): pass

@dataclass(frozen=True)
class PBoolNode(BExp): 
    bexp: str

@dataclass(frozen=True)
class OrNode(BExp): 
    eb1: BExp
    eb2: BExp

@dataclass(frozen=True)
class AndNode(BExp): 
    eb1: BExp
    eb2: BExp

@dataclass(frozen=True)
class NotNode(BExp): 
    eb: BExp

@dataclass(frozen=True)
class Skip(BExp):
    pass

#transitions
class Variant: 
    pass

class Reject(Variant): pass
class Acc(Variant): pass
class Brk(Variant): pass
class Ret(Variant): pass
class Exc(Variant): pass
class Con(Variant): pass

@dataclass(frozen=True)
class To(Variant):
    state: int
    pact: Any

@dataclass(frozen=True)
class Jmp(Variant):
    label: str


def pprint_res(res: Variant) -> str:
    if isinstance(res, Reject): return "Reject"
    if isinstance(res, Acc): return "Accept"
    if isinstance(res, To): return f"to s{res.state}, pact({res.pact})"
    if isinstance(res, Brk): return "Break"
    if isinstance(res, Ret): return "Returns"
    if isinstance(res, Jmp): return f"Jmp {res.label}"
    if isinstance(res, Exc): return "Exception"
    return "Unknown"

PStateType = Callable[[], List[Tuple[BExp, Variant]]]

def uni_cont(p_state1: PStateType, p_state2: PStateType) -> PStateType:
    def closure() -> List[Tuple[BExp, Variant]]:
        res = []
        for guard1, val1 in p_state1():
            if isinstance(val1, Acc):
                for guard2, val2 in p_state2():
                    res.append((AndNode(guard1, guard2), val2))
            else:
                res.append((guard1, val1))
        return res
    return closure

def exc_cont(p_state1: PStateType, p_state2: PStateType) -> PStateType:
    def closure() -> List[Tuple[BExp, Variant]]:
        res = []
        for guard1, val1 in p_state1():
            if isinstance(val1, Exc):
                for guard2, val2 in p_state2():
                    res.append((AndNode(guard1, guard2), val2))
            else:
                res.append((guard1, val1))
        return res
    return closure

def continue_cont(p_state1: PStateType, p_state2: PStateType) -> PStateType:
    def closure() -> List[Tuple[BExp, Variant]]:
        res = []
        for guard1, val1 in p_state1():
            if isinstance(val1, Con) or isinstance(val1, Acc):
                for guard2, val2 in p_state2():
                    res.append((AndNode(guard1, guard2), val2))
            else:
                res.append((guard1, val1))
        return res
    return closure

@dataclass
class Automaton:
    states: Set[int]
    labels: Set[str]
    p_bools: Set[Any]
    start: int
    trans: Callable[[int], PStateType]
    jumps: Callable[[str], PStateType]

    def to_gkat_automaton(self) -> GKATAutomaton:
        resolved_jumps = resolve_jumps(self.jumps, self.labels)

        explored_states: Set[int] = set()
        todo_states: List[int] = [self.start] if self.start is not None else []
        final_trans_map: Dict[int, List[Tuple[BExp, Any]]] = {}

        while todo_states:
            s = todo_states.pop(0)
            if s in explored_states:
                continue

            explored_states.add(s)
            fully_resolved = []

            for guard, res in self.trans(s)():
                if isinstance(res, Jmp):
                    for j_guard, j_res in resolved_jumps(res.label)():
                        fully_resolved.append((AndNode(guard, j_guard), j_res))
                else:
                    fully_resolved.append((guard, res))

            state_clean_paths = []
            for guard, res in fully_resolved:
                if isinstance(res, (Acc, Ret)):
                    state_clean_paths.append((guard, GKATAccept()))
                elif isinstance(res, To):
                    state_clean_paths.append((guard, GKATTo(state=res.state, pact=res.pact)))
                    if res.state not in explored_states and res.state not in todo_states:
                        todo_states.append(res.state)
            
            if state_clean_paths:
                final_trans_map[s] = state_clean_paths

        return GKATAutomaton(p_bools=self.p_bools, trans_map=final_trans_map, start=self.start)

def resolve_jumps(jumps_fn: Callable[[str], PStateType], labels: Set[str]) -> Callable[[str], PStateType]:
    jump_cache: Dict[str, List[Tuple[BExp, Variant]]] = {}

    def compute_rec(l: str, visited: Set[str]) -> List[Tuple[BExp, Variant]]:
        if l in visited:
            return [(OneNode(), Reject())]
        if l in jump_cache:
            return jump_cache[l]

        current_visited = visited.union({l})
        resolved_paths = []

        for guard, res in jumps_fn(l)():
            if isinstance(res, Jmp):
                for nested_guard, nested_res in compute_rec(res.label, current_visited):
                    resolved_paths.append((AndNode(guard, nested_guard), nested_res))
            else:
                resolved_paths.append((guard, res))
        return resolved_paths

    for label in labels:
        jump_cache[label] = compute_rec(label, set())

    return lambda l: lambda: jump_cache.get(l, [(OneNode(), Reject())])

@dataclass
class AutomatonPStart:
    states: Set[int]
    labels: Set[str]
    p_bools: Set[str]
    p_start: PStateType
    trans: Callable[[int], PStateType]
    jumps: Callable[[str], PStateType]

    def shift_and_combine(self, other: 'AutomatonPStart') -> 'AutomatonPStart':
        max_left = max(self.states) if self.states else 0
        shifted_right_states = {s + max_left for s in other.states}
        
        def shift_res(res: Variant) -> Variant:
            if isinstance(res, To):
                return To(state=res.state + max_left, pact=res.pact)
            return res

        def combined_trans(s: int) -> PStateType:
            def closure() -> List[Tuple[BExp, Variant]]:
                if s in self.states:
                    return self.trans(s)()
                return [(g, shift_res(v)) for g, v in other.trans(s - max_left)()]
            return closure

        def combined_jump(l: str) -> PStateType:
            def closure() -> List[Tuple[BExp, Variant]]:
                if l in self.labels:
                    return self.jumps(l)()
                elif l in other.labels:
                    return [(g, shift_res(v)) for g, v in other.jumps(l)()]
                return [(OneNode(), Reject())]
            return closure

        return AutomatonPStart(
            states=self.states.union(shifted_right_states),
            labels=self.labels.union(other.labels),
            p_bools=self.p_bools.union(other.p_bools),
            p_start=self.p_start,
            trans=combined_trans,
            jumps=combined_jump
        )

    def to_mid_automaton(self) -> Automaton:
        new_start_id = (max(self.states) if self.states else 0) + 1
        return Automaton(
            states=self.states.union({new_start_id}), 
            labels=self.labels, 
            p_bools=self.p_bools,
            start=new_start_id, 
            trans=lambda s: self.p_start if s == new_start_id else self.trans(s), 
            jumps=self.jumps
        )

    def to_gkat_automaton(self) -> GKATAutomaton:
        return self.to_mid_automaton().to_gkat_automaton()

def resolve_break(p_state: PStateType) -> PStateType:
    return lambda: [(g, Acc() if isinstance(v, Brk) else v) for g, v in p_state()]

#state generator
class StateGenerator:
    def __init__(self):
        self.counter = 1

    def fresh(self) -> int:
        self.counter += 1
        return self.counter

# Thompson Construction for CFGKAT
def thomp_contr(exp: Any, state_gen: Any) -> AutomatonPStart:
    p_bools = p_bools_of(exp)

    if exp is None:
        return AutomatonPStart(
            states=set(), labels=set(), p_bools=p_bools,
            p_start=lambda: [(OneNode(), Acc())],
            trans=lambda s: lambda: [], jumps=lambda l: lambda: []
        )

    if isinstance(exp, Test):
        return AutomatonPStart(
            states=set(), labels=set(), p_bools=p_bools,
            p_start=lambda: [(exp.bexp, Acc()), (NotNode(exp.bexp), Reject())],
            trans=lambda s: lambda: [], jumps=lambda l: lambda: []
        )

    elif isinstance(exp, Action):
        s1 = state_gen.fresh()
        return AutomatonPStart(
            states={s1}, labels=set(), p_bools=p_bools,
            p_start=lambda: [(OneNode(), To(state=s1, pact=exp.pact))],
            trans=lambda s: lambda: [(OneNode(), Acc())] if s == s1 else [],
            jumps=lambda l: lambda: []
        )

    elif isinstance(exp, Seq):
        a1 = thomp_contr(exp.e1, state_gen)
        a2 = thomp_contr(exp.e2, state_gen)
        comb = a1.shift_and_combine(a2)

        max_left = max(a1.states) if a1.states else 0
        shifted_right_start = lambda: [(g, To(state=v.state + max_left, pact=v.pact) if isinstance(v, To) else v) for g, v in a2.p_start()]

        return AutomatonPStart(
            states=comb.states, labels=comb.labels, p_bools=p_bools,
            p_start=uni_cont(a1.p_start, shifted_right_start),
            trans=lambda s: uni_cont(comb.trans(s), shifted_right_start) if s in a1.states else comb.trans(s),
            jumps=lambda l: uni_cont(comb.jumps(l), shifted_right_start) if l in a1.labels else comb.jumps(l)
        )

    elif isinstance(exp, If):
        a1 = thomp_contr(exp.e1, state_gen)
        a2 = thomp_contr(exp.e2, state_gen)
        comb = a1.shift_and_combine(a2)

        max_left = max(a1.states) if a1.states else 0
        shifted_right_start = lambda: [(g, To(state=v.state + max_left, pact=v.pact) if isinstance(v, To) else v) for g, v in a2.p_start()]

        def if_start() -> List[Tuple[BExp, Any]]:
            res = []
            for g, v in a1.p_start(): res.append((AndNode(exp.cond, g), v))
            for g, v in shifted_right_start(): res.append((AndNode(NotNode(exp.cond), g), v))
            return res

        return AutomatonPStart(
            states=comb.states, labels=comb.labels, p_bools=p_bools,
            p_start=if_start, trans=comb.trans, jumps=comb.jumps
        )

    elif isinstance(exp, While):
        a = thomp_contr(exp.body, state_gen)
        
        def loop_pstart() -> List[Tuple[BExp, Any]]:
            res = []
            for g, v in a.p_start():
                is_zero_step = isinstance(v, Acc) or isinstance(v, Con)
                res.append((AndNode(exp.cond, g), Reject() if is_zero_step else v))
            res.append((NotNode(exp.cond), Acc()))
            return res
        
        resolved_pstart = resolve_break(loop_pstart)

        return AutomatonPStart(
            states=a.states, labels=a.labels, p_bools=p_bools,
            p_start=resolved_pstart,
            trans=lambda s: resolve_break(continue_cont(a.trans(s), resolved_pstart)),
            jumps=lambda l: resolve_break(continue_cont(a.jumps(l), resolved_pstart))
        )

    elif isinstance(exp, Try):
        a1 = thomp_contr(exp.body, state_gen)
        a2 = thomp_contr(exp.handler, state_gen)
        comb = a1.shift_and_combine(a2)

        max_left = max(a1.states) if a1.states else 0
        shifted_right_start = lambda: [(g, To(state=v.state + max_left, pact=v.pact) if isinstance(v, To) else v) for g, v in a2.p_start()]

        return AutomatonPStart(
            states=comb.states, labels=comb.labels, p_bools=p_bools,
            p_start=exc_cont(a1.p_start, shifted_right_start),
            trans=lambda s: exc_cont(comb.trans(s), shifted_right_start) if s in a1.states else comb.trans(s),
            jumps=lambda l: exc_cont(comb.jumps(l), shifted_right_start) if l in a1.labels else comb.jumps(l)
        )
    
    elif isinstance(exp, Switch):
        # Base case: default branch
        res_a = thomp_contr(exp.default, state_gen)
        # For default, the guarded entry and the fallthrough entry are identical
        fallthrough_start = res_a.p_start

        for guard, body in reversed(exp.cases):
            b_a = thomp_contr(body, state_gen)
            comb = b_a.shift_and_combine(res_a)
            max_l = max(b_a.states) if b_a.states else 0
            
            # 1. Shifted fallthrough entry to the next branch (UNGUARDED)
            sh_fallthrough = lambda ft=fallthrough_start, m=max_l: [
                (g, To(v.state + m, v.pact) if isinstance(v, To) else v)
                for g, v in ft()
            ]

            # 2. Shifted guarded entry for when the guard fails (ELSE branch)
            sh_else = lambda a=res_a, m=max_l: [
                (g, To(v.state + m, v.pact) if isinstance(v, To) else v)
                for g, v in a.p_start()
            ]

            # 3. Always apply uni_cont (it handles empty blocks and jumps perfectly)
            curr_fallthrough = uni_cont(b_a.p_start, sh_fallthrough)

            # 4. Guarded switch dispatch entry point
            def switch_step(g_cond=guard, s_then=curr_fallthrough, s_else=sh_else):
                return [(AndNode(g_cond, g), v) for g, v in s_then()] + \
                       [(AndNode(NotNode(g_cond), g), v) for g, v in s_else()]

            res_a = AutomatonPStart(
                states=comb.states,
                labels=comb.labels,
                p_bools=comb.p_bools,
                p_start=switch_step,
                trans=lambda s, c=comb, sh_ft=sh_fallthrough, b_st=b_a.states: (
                    uni_cont(c.trans(s), sh_ft) if s in b_st else c.trans(s)
                ),
                jumps=lambda l, c=comb, sh_ft=sh_fallthrough, b_lbl=b_a.labels: (
                    uni_cont(c.jumps(l), sh_ft) if l in b_lbl else c.jumps(l)
                )
            )

            # Update fallthrough entry for the next iteration to the current case's body
            fallthrough_start = curr_fallthrough

        return AutomatonPStart(
            states=res_a.states, labels=res_a.labels, p_bools=p_bools,
            p_start=resolve_break(res_a.p_start),
            trans=lambda s: resolve_break(res_a.trans(s)),
            jumps=lambda l: resolve_break(res_a.jumps(l))
        )
    
    elif isinstance(exp, Skip):
        return AutomatonPStart(states=set(), labels=set(), p_bools=p_bools, p_start=lambda: [(OneNode(), Acc())], trans=lambda s: lambda: [], jumps=lambda l: lambda: [])
    elif isinstance(exp, Break):
        return AutomatonPStart(states=set(), labels=set(), p_bools=p_bools, p_start=lambda: [(OneNode(), Brk())], trans=lambda s: lambda: [], jumps=lambda l: lambda: [])
    elif isinstance(exp, Return):
        return AutomatonPStart(states=set(), labels=set(), p_bools=p_bools, p_start=lambda: [(OneNode(), Ret())], trans=lambda s: lambda: [], jumps=lambda l: lambda: [])
    elif isinstance(exp, Goto):
        return AutomatonPStart(states=set(), labels=set(), p_bools=p_bools, p_start=lambda: [(OneNode(), Jmp(label=exp.label))], trans=lambda s: lambda: [], jumps=lambda l: lambda: [])
    elif isinstance(exp, Label):
        return AutomatonPStart(states=set(), labels={exp.name}, p_bools=p_bools, p_start=lambda: [(OneNode(), Acc())], trans=lambda s: lambda: [], jumps=lambda l: lambda: [(OneNode(), Acc())] if exp.name == l else [(OneNode(), Reject())])
    elif isinstance(exp, Throw):
        return AutomatonPStart(states=set(), labels=set(), p_bools=p_bools, p_start=lambda: [(OneNode(), Exc())], trans=lambda s: lambda: [], jumps=lambda l: lambda: [])
    elif isinstance(exp, Continue):
        return AutomatonPStart(states=set(), labels=set(), p_bools=p_bools, p_start=lambda: [(OneNode(), Con())], trans=lambda s: lambda: [], jumps=lambda l: lambda: [])
    return AutomatonPStart(states=set(), labels=set(), p_bools=p_bools, p_start=lambda: [(OneNode(), Reject())], trans=lambda s: lambda: [], jumps=lambda l: lambda: [])

def p_bools_of(exp: Any) -> Set[str]:
    if exp is None: return set()
    def collect_bexp(bexp: Any) -> Set[str]:
        if bexp is None: return set()
        if isinstance(bexp, PBoolNode): return {bexp.bexp}
        if isinstance(bexp, NotNode): return collect_bexp(bexp.eb)
        if isinstance(bexp, (AndNode, OrNode)): return collect_bexp(bexp.eb1).union(collect_bexp(bexp.eb2))
        if isinstance(bexp, str): return {bexp}
        return set()

    if isinstance(exp, Test): return collect_bexp(exp.bexp)
    elif isinstance(exp, Seq): return p_bools_of(exp.e1).union(p_bools_of(exp.e2))
    elif isinstance(exp, If): return collect_bexp(exp.cond).union(p_bools_of(exp.e1)).union(p_bools_of(exp.e2))
    elif isinstance(exp, While): return collect_bexp(exp.cond).union(p_bools_of(exp.body))
    elif isinstance(exp, Try): return p_bools_of(exp.body).union(p_bools_of(exp.handler))
    elif isinstance(exp, Switch):
        res = set()
        for guard, body in exp.cases:
            res = res.union(collect_bexp(guard)).union(p_bools_of(body))
        return res.union(p_bools_of(exp.default))
    return set()

def pprint(exp: Any, indent: int = 0) -> str:
    p = "  " * indent
    if exp is None:
        return f"{p}None"

    if isinstance(exp, Seq):
        e1_str = pprint(exp.e1, indent + 1).lstrip()
        e2_str = pprint(exp.e2, indent + 1).lstrip()
        return f"{p}Seq(\n{p}  e1={e1_str},\n{p}  e2={e2_str}\n{p})"

    if isinstance(exp, If):
        cond_str = pprint_bexp(exp.cond)
        e1_str = pprint(exp.e1, indent + 1).lstrip()
        e2_str = pprint(exp.e2, indent + 1).lstrip() if exp.e2 is not None else "None"
        return f"{p}If(\n{p}  cond={cond_str},\n{p}  e1={e1_str},\n{p}  e2={e2_str}\n{p})"

    if isinstance(exp, Try):
        body_str = pprint(exp.body, indent + 1).lstrip()
        handler_str = pprint(exp.handler, indent + 1).lstrip()
        return f"{p}Try(\n{p}  body={body_str},\n{p}  handler={handler_str}\n{p})"

    if isinstance(exp, While):
        cond_str = pprint_bexp(exp.cond)
        body_str = pprint(exp.body, indent + 1).lstrip()
        return f"{p}While(\n{p}  cond={cond_str},\n{p}  body={body_str}\n{p})"

    if isinstance(exp, Switch):
        lines = [f"{p}Switch("]
        lines.append(f"{p}  cases=[")
        for g, b in exp.cases:
            b_str = pprint(b, indent + 2).lstrip()
            lines.append(f"{p}    ({pprint_bexp(g)}, {b_str}),")
        lines.append(f"{p}  ],")
        def_str = pprint(exp.default, indent + 1).lstrip()
        lines.append(f"{p}  default={def_str}")
        lines.append(f"{p})")
        return "\n".join(lines)

    if isinstance(exp, Test):
        return f"{p}Test({pprint_bexp(exp.bexp)})"

    if isinstance(exp, Action):
        pact_val = getattr(exp.pact, "name", str(exp.pact))
        return f"{p}Action(pact='{pact_val}')"

    if isinstance(exp, Goto):
        return f"{p}Goto(label='{exp.label}')"

    if isinstance(exp, Label):
        return f"{p}Label(name='{exp.name}')"

    if isinstance(exp, Return):
        return f"{p}Return()"

    if isinstance(exp, Throw):
        return f"{p}Throw()"

    if isinstance(exp, Break):
        return f"{p}Break()"

    if isinstance(exp, Continue):
        return f"{p}Continue()"

    # Any custom AST or leaf fallback
    cls_name = exp.__class__.__name__
    return f"{p}{cls_name}()"

def number_of_nodes(exp: Any) -> int:
    if exp is None:
        return 0
    if isinstance(exp, Seq):
        return number_of_nodes(exp.e1) + number_of_nodes(exp.e2)
    if isinstance(exp, If):
        return 1 + number_of_nodes(exp.cond) + number_of_nodes(exp.e1) + number_of_nodes(exp.e2)
    if isinstance(exp, While):
        return 1 + number_of_nodes(exp.cond) + number_of_nodes(exp.body)
    if isinstance(exp, Try):
        return number_of_nodes(exp.body) + number_of_nodes(exp.handler)
    if isinstance(exp, Switch):
        total = 0
        for guard, body in exp.cases:
            total += number_of_nodes(guard) + number_of_nodes(body)
        return total + number_of_nodes(exp.default)
    return 1

def pprint_bexp(bexp: Any) -> str:
    if isinstance(bexp, OneNode) or bexp == "1" or bexp is True:
        return "OneNode()"
    if isinstance(bexp, ZeroNode) or bexp == "0" or bexp is False:
        return "ZeroNode()"
    if isinstance(bexp, PBoolNode):
        return f"PBoolNode(bexp='{bexp.bexp}')"
    if isinstance(bexp, NotNode):
        return f"NotNode({pprint_bexp(bexp.eb)})"
    if isinstance(bexp, AndNode):
        return f"AndNode({pprint_bexp(bexp.eb1)}, {pprint_bexp(bexp.eb2)})"
    if isinstance(bexp, OrNode):
        return f"OrNode({pprint_bexp(bexp.eb1)}, {pprint_bexp(bexp.eb2)})"
    return str(bexp)