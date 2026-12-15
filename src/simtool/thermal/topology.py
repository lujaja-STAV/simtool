"""Thermal network defined in the motor model file (REQ-THERM-051, Appendix A.7 of ``docs/requirements/thermal.md``).

Optional section ``topology`` of the model file::

    topology:
      nodes: {WS: Stator copper in slots, …}     # nodes with mass; capacity C_<node> in `network`
      air: {AI: Inner air, AE: Outer air}        # nodes without mass; AE (outer air) is required
      conduction: [[WS, WE, G_WSE], …]           # constant conductance <param>
      convection: [[TY, AE, G_YE], …]            # <prefix>0 + <prefix>1·u, u = (|n|/n_max)^U_EXP
      losses: {stator_copper: {WS: PHI, WE: 1 - PHI}, …}   # share of each loss type in each node
      results: {winding: {…}, rotor: {…}, yoke: {…}}       # weighted means of nodes
      initial: {WS: Ts, …}                       # every node with mass, from Ts, Ty, Tr, Ta

Shares, weights and initial temperatures are expressions: numbers, names of network parameters (and ``Ts``, ``Ty``,
``Tr``, ``Ta`` in ``initial``), ``+ - * /`` and parentheses. :func:`check` checks the structure of the section;
:func:`validate` checks the values of the shares and weights with a set of network parameters.
"""
from __future__ import annotations

import ast
import re

LOSS_TYPES = ("stator_copper", "rotor_copper", "iron", "harmonic_stator", "harmonic_rotor", "additional", "friction")
RESULT_KEYS = ("winding", "rotor", "yoke")
INITIAL_VARS = ("Ts", "Ty", "Tr", "Ta")
OUTER_AIR = "AE"
_KEYS = ("nodes", "air", "conduction", "convection", "losses", "results", "initial")
_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9]*$")
_PARAM = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
TOL = 1e-6


class Expr:
    """Arithmetic expression of numbers and names: + - * / and parentheses only."""

    _OPS = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
            ast.Div: lambda a, b: a / b}

    def __init__(self, src):
        if isinstance(src, bool) or not isinstance(src, (int, float, str)):
            raise ValueError(f"«{src}»: a number or an expression is expected")
        self.src = str(src).strip()
        try:
            tree = ast.parse(self.src, mode="eval")
        except SyntaxError:
            raise ValueError(f"«{self.src}»: not a valid expression") from None
        self.names: set[str] = set()
        self._check(tree.body)
        self.tree = tree.body

    def _check(self, n):
        if isinstance(n, ast.BinOp) and type(n.op) in self._OPS:
            self._check(n.left)
            self._check(n.right)
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            self._check(n.operand)
        elif isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            pass
        elif isinstance(n, ast.Name):
            self.names.add(n.id)
        else:
            raise ValueError(f"«{self.src}»: only numbers, parameter names, + - * / and parentheses are allowed")

    def __call__(self, env: dict) -> float:
        def ev(n):
            if isinstance(n, ast.BinOp):
                return self._OPS[type(n.op)](ev(n.left), ev(n.right))
            if isinstance(n, ast.UnaryOp):
                v = ev(n.operand)
                return -v if isinstance(n.op, ast.USub) else v
            if isinstance(n, ast.Constant):
                return float(n.value)
            return float(env[n.id])
        try:
            return float(ev(self.tree))
        except ZeroDivisionError:
            raise ValueError(f"«{self.src}»: division by zero") from None

    def __repr__(self):
        return self.src


def _shares(sec, path, nodes, E) -> dict:
    """{node: Expr} of a mapping of node -> expression."""
    out = {}
    if not isinstance(sec, dict) or not sec:
        E.append(f"{path}: a mapping {{node: share}} is expected")
        return out
    for k, v in sec.items():
        if str(k) not in nodes:
            E.append(f"{path}: «{k}» is not a node of the topology")
            continue
        try:
            out[str(k)] = Expr(v)
        except ValueError as exc:
            E.append(f"{path}.{k}: {exc}")
    return out


def check(d) -> tuple[list[str], dict | None]:
    """Structural problems of a ``topology`` section, and the compiled topology when there is none.

    The compiled topology: ``nodes`` (mass nodes, in order), ``air``, ``labels``, ``conduction`` [(a, b, param)],
    ``convection`` [(a, b, prefix)], ``losses`` {type: {node: Expr}}, ``results`` {key: {node: Expr}},
    ``initial`` {node: Expr}, ``params`` (the network parameters it names) and ``source`` (the section as given)."""
    E: list[str] = []
    if not isinstance(d, dict):
        return ["topology: a section is expected (A.7)"], None
    E.extend(f"topology: unknown key «{k}» (allowed: {', '.join(_KEYS)})" for k in d if k not in _KEYS)
    labels: dict[str, str] = {}

    def node_map(key, mass):
        sec = d.get(key)
        if not isinstance(sec, dict) or not sec:
            E.append(f"topology.{key}: a mapping {{name: description}} of one or more nodes is expected")
            return []
        out = []
        for k, v in sec.items():
            k = str(k)
            if not _NAME.match(k):
                E.append(f"topology.{key}: node name «{k}»: letters and digits only, starting with a letter")
            elif k in labels:
                E.append(f"topology.{key}: node «{k}» is declared twice")
            elif k in INITIAL_VARS:
                E.append(f"topology.{key}: «{k}» is reserved for the initial temperatures")
            else:
                labels[k] = str(v) if v not in (None, "") else k
                out.append(k)
        return out
    nodes = node_map("nodes", True)
    air = node_map("air", False)
    if air and OUTER_AIR not in air:
        E.append(f"topology.air: the outer air «{OUTER_AIR}» is required (it is the node connected to the ambient)")
    allnodes = set(nodes) | set(air)
    params: set[str] = {f"C_{k}" for k in nodes}

    def links(key, conv):
        out = []
        rows = d.get(key)
        if rows is None:
            rows = []
        if not isinstance(rows, list):
            E.append(f"topology.{key}: a list of [node, node, parameter] is expected")
            return out
        for i, r in enumerate(rows, 1):
            p = f"topology.{key}[{i}]"
            if not isinstance(r, (list, tuple)) or len(r) != 3 or not all(isinstance(x, str) for x in r):
                E.append(f"{p}: [node, node, parameter] is expected")
                continue
            a, b, k = r
            bad = [x for x in (a, b) if x not in allnodes]
            if bad:
                E.append(f"{p}: «{', '.join(bad)}» is not a node of the topology")
                continue
            if a == b:
                E.append(f"{p}: a link joins two different nodes")
                continue
            if not _PARAM.match(k):
                E.append(f"{p}: «{k}» is not a parameter name")
                continue
            out.append((a, b, k))
            params.update((k + "0", k + "1") if conv else (k,))
        return out
    conduction = links("conduction", False)
    convection = links("convection", True)

    losses: dict = {}
    ls = d.get("losses")
    if not isinstance(ls, dict):
        E.append(f"topology.losses: a section with the loss types {', '.join(LOSS_TYPES)} is expected")
        ls = {}
    E.extend(f"topology.losses: unknown loss type «{k}» (allowed: {', '.join(LOSS_TYPES)})" for k in ls if k not in LOSS_TYPES)
    for t in LOSS_TYPES:
        if t not in ls:
            if isinstance(d.get("losses"), dict):
                E.append(f"topology.losses.{t}: missing (every loss type must be allocated)")
            continue
        losses[t] = _shares(ls[t], f"topology.losses.{t}", allnodes, E)
    results: dict = {}
    rs = d.get("results")
    if not isinstance(rs, dict):
        E.append(f"topology.results: a section with {', '.join(RESULT_KEYS)} is expected")
        rs = {}
    E.extend(f"topology.results: unknown result «{k}» (allowed: {', '.join(RESULT_KEYS)})" for k in rs if k not in RESULT_KEYS)
    for k in RESULT_KEYS:
        if k not in rs:
            if isinstance(d.get("results"), dict):
                E.append(f"topology.results.{k}: missing")
            continue
        results[k] = _shares(rs[k], f"topology.results.{k}", set(nodes), E)
    initial: dict = {}
    ini = d.get("initial")
    if not isinstance(ini, dict):
        E.append("topology.initial: a mapping {node: expression of Ts, Ty, Tr, Ta} is expected")
        ini = {}
    for k, v in ini.items():
        if str(k) not in nodes:
            E.append(f"topology.initial: «{k}» is not a node with mass")
            continue
        try:
            initial[str(k)] = Expr(v)
        except ValueError as exc:
            E.append(f"topology.initial.{k}: {exc}")
    if isinstance(d.get("initial"), dict):
        E.extend(f"topology.initial.{k}: missing (every node with mass needs its initial temperature)"
                 for k in nodes if k not in ini)
    for sec in [*losses.values(), *results.values()]:
        for e in sec.values():
            params.update(e.names)
    for e in initial.values():
        params.update(n for n in e.names if n not in INITIAL_VARS)
    bad_names = sorted(n for n in params if n in allnodes)
    E.extend(f"topology: «{n}» is used as a parameter but is also a node name" for n in bad_names)
    if nodes and OUTER_AIR in air and not E:
        adj: dict[str, set] = {k: set() for k in allnodes}
        for a, b, _ in conduction + convection:
            adj[a].add(b)
            adj[b].add(a)
        seen, todo = {OUTER_AIR}, [OUTER_AIR]
        while todo:
            for m in adj[todo.pop()]:
                if m not in seen:
                    seen.add(m)
                    todo.append(m)
        lone = [k for k in (*nodes, *air) if k not in seen]
        if lone:
            E.append(f"topology: {', '.join(lone)} not connected through links to the outer air {OUTER_AIR}: "
                     "the network would have no solution")
    if E:
        return E, None
    return [], {"nodes": nodes, "air": air, "labels": labels, "conduction": conduction, "convection": convection,
                "losses": losses, "results": results, "initial": initial, "params": sorted(params), "source": d}


def validate(topo: dict, p: dict) -> list[str]:
    """Problems of the shares and weights with the network parameters ``p``: every share within 0…1, the shares of
    each loss type and the weights of each result adding up to 1."""
    E = []
    missing = [k for k in topo["params"] if k not in p]
    if missing:
        return [f"topology: network parameter{'s' if len(missing) > 1 else ''} {', '.join(missing)} not given"]
    for group, secs, what in (("losses", topo["losses"], "shares"), ("results", topo["results"], "weights")):
        for t, sec in secs.items():
            vals = {}
            for k, e in sec.items():
                try:
                    vals[k] = e(p)
                except ValueError as exc:
                    E.append(f"topology.{group}.{t}.{k}: {exc}")
                    continue
                if not -TOL <= vals[k] <= 1 + TOL:
                    E.append(f"topology.{group}.{t}.{k} = {e} = {vals[k]:.4g}: it must be between 0 and 1")
            if len(vals) == len(sec) and abs(sum(vals.values()) - 1) > TOL:
                E.append(f"topology.{group}.{t}: the {what} add up to {sum(vals.values()):.4g}, not 1")
    return E


def to_source(topo: dict | None) -> dict | None:
    """The section as written in the file (for saving a model back)."""
    return None if topo is None else topo["source"]
