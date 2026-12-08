"""Check the Custom Code tab, and move pasted widget code into the design.

Everything here works on the syntax tree: pasted code is **never executed**.

``problems`` finds code that cannot work in the Custom Code tab, with line
numbers. ``extract`` takes a program (or a fragment) apart:

* widgets created with plain values, and their pack/grid/place calls, become
  design nodes;
* everything else stays the user's code. Start-up statements move, in their
  original order, into ``setup(self)``, which runs once the design is built;
  functions and methods are copied line by line.

Anything not understood (loops, computed layouts, other toolkits) is left in the
code, where it still runs, and is listed in ``Plan.notes``.
"""
from __future__ import annotations

import ast
import copy
import inspect
import re
from collections import Counter
from dataclasses import dataclass, field

import customtkinter as ctk

from visual_customtkinter_studio.core.code_generator import LAYOUT_OPTIONS, safe_identifier, string_lines
from visual_customtkinter_studio.core.importer import CTK_TO_TYPE, _ctk_class
from visual_customtkinter_studio.core.widget_node import new_node

_WINDOWS = {"CTk", "Tk"}
_FRAGMENT_OWNERS = {"self", "app", "root", "window"}    # the window, in code that does not create one
_NOT_WIDGETS = {"CTkFont", "CTkImage", "CTkToplevel", "CTkInputDialog"}
# constructor arguments CTk's configure() does not take: these must be plain values
_CONSTRUCTOR_ONLY = {"orientation", "onvalue", "offvalue", "value", "activate_scrollbars",
                     "overwrite_preferred_drawing_method", "round_width_to_even_numbers",
                     "round_height_to_even_numbers"}
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_IMPORTS = (ast.Import, ast.ImportFrom)


class CodeSyncError(Exception):
    def __init__(self, line, message):
        super().__init__(f"line {line}: {message}")
        self.line, self.message = line, message


class _Stays(Exception):
    """Why a widget stays in the code."""


# --- reading the tree ------------------------------------------------------
def _callee(node):
    """``"CTk"`` for both ``ctk.CTk(...)`` and ``CTk(...)``; "" if not a call."""
    if not isinstance(node, ast.Call):
        return ""
    return getattr(node.func, "attr", None) or getattr(node.func, "id", None) or ""


def _is_window_class(node):
    return isinstance(node, ast.ClassDef) and any(
        (getattr(b, "attr", None) or getattr(b, "id", None)) in _WINDOWS for b in node.bases)


def _is_main_guard(node):
    return isinstance(node, ast.If) and not node.orelse and isinstance(node.test, ast.Compare) \
        and isinstance(node.test.left, ast.Name) and node.test.left.id == "__name__"


def _runs_now(node):
    """Walk the code that runs immediately, skipping the bodies of functions."""
    yield node
    if not isinstance(node, _FUNCTIONS + (ast.Lambda,)):
        for child in ast.iter_child_nodes(node):
            yield from _runs_now(child)


def _bound(node):
    """Names a statement assigns in its own scope."""
    if isinstance(node, ast.ClassDef):
        return {node.name}
    out = set()
    for n in _runs_now(node):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            out.add(n.id)
        elif isinstance(n, _IMPORTS):
            out |= {(a.asname or a.name).split(".")[0] for a in n.names}
        elif isinstance(n, _FUNCTIONS + (ast.ClassDef, ast.ExceptHandler)) and n.name:
            out.add(n.name)
    return out


def _loads(node):
    return Counter(n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load))


def _window_line(tree):
    """The line where the code starts building its own window, or None."""
    lines = [n.lineno for n in ast.walk(tree) if _is_window_class(n) or _callee(n) in _WINDOWS]
    lines += [n.lineno for n in _runs_now(tree) if _callee(n) == "mainloop"]
    return min(lines, default=None)


def problems(code: str, program=False) -> list[tuple[int, str]]:
    """``(line, message)`` for everything that cannot work in the Custom Code tab.

    ``program``: the tab holds a complete imported program, so only its syntax matters.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return [(e.lineno or 1, e.msg)]
    except ValueError as e:                     # e.g. null bytes
        return [(1, str(e))]
    if program:
        return []
    line = _window_line(tree)
    if line:
        return [(line, "this opens its own window, not your design")]
    found = []
    bound = set().union(*map(_bound, tree.body))
    for node in tree.body:
        if isinstance(node, _FUNCTIONS) and node.name == "__init__":
            found.append((node.lineno, "__init__ belongs to the generated app; use setup(self) instead"))
        elif isinstance(node, _FUNCTIONS + (ast.ClassDef,)) and node.name in ("build_ui", "App"):
            found.append((node.lineno, f"'{node.name}' is a name the generated code uses; please rename it"))
        for n in _runs_now(node):
            if isinstance(n, ast.Name) and n.id in ("self", "app") and n.id not in bound:
                found.append((n.lineno, f"'{n.id}' does not exist yet here; move this line into setup(self)"))
                break
    return sorted(found)


# --- the result ------------------------------------------------------------
@dataclass
class Origin:
    """Where a widget comes from in the source (used by source_sync)."""
    call: ast.Call                                      # ctk.CTkButton(...)
    layout: ast.Call                                    # ....pack(...)
    target: ast.AST | None                              # the variable or attribute it is kept in
    scope: object
    late: set                                           # arguments the studio cannot read
    stmts: list                                         # every statement that only concerns this widget
    calls: list                                         # [call] + configure() calls, in order
    outer: ast.Call | None = None                       # ._parent_frame.configure(width=, height=)
    last_tab: ast.stmt | None = None


@dataclass
class Plan:
    """What ``extract`` found. The model only changes in ``apply_to``."""
    nodes: list = field(default_factory=list)
    top: list = field(default_factory=list)             # the nodes directly in the window
    settings: dict = field(default_factory=dict)
    weights: dict = field(default_factory=dict)         # grid weights of the window
    code: str = ""
    notes: list = field(default_factory=list)           # (line, why a widget stays in the code)
    own_window: bool = False
    origins: dict = field(default_factory=dict)         # node id -> Origin

    def apply_to(self, model, window=True):
        """Add the widgets; with ``window`` also take over its title, size and theme."""
        with model.batch():
            root = model.get(model.root_id)
            model.nodes.update({n.id: n for n in self.nodes})
            for node in self.top:
                node.parent_id = root.id
                root.children.append(node.id)
            if window:
                model.settings.update(self.settings)
            if self.weights:
                root.geometry["weights"] = self.weights
            model.custom_code = self.code
            model._notify()


class _Scope:
    def __init__(self, owner, is_module=False):
        self.owners = {owner} if owner else set()       # variables that hold the window
        self.window = owner or "self"                   # how remaining code refers to it
        self.names = {}                                 # variable -> (node, tab)
        self.is_module = is_module


class _Substitute(ast.NodeTransformer):
    """Loop variables replaced by their value in one round of the loop."""

    def __init__(self, values):
        self.values = values

    def visit_Name(self, node):
        if isinstance(node.ctx, ast.Load) and node.id in self.values:
            return ast.copy_location(ast.parse(repr(self.values[node.id]), mode="eval").body, node)
        return node

    def visit_Lambda(self, node):
        own = {a.arg for a in node.args.args + node.args.kwonlyargs}
        if set(_loads(node.body)) & set(self.values) - own:
            raise LookupError                   # it would see the variable's last value
        node.args = self.visit(node.args)
        return node


class _Extractor:
    def __init__(self, code, registry, taken, link=False):
        self.link = link                # ids follow from the position in the source
        self.types = {**CTK_TO_TYPE, "_FileUpload": "FileUpload"} if link else CTK_TO_TYPE
        self.ids = Counter()
        self.stmt = None                # the statement being lifted
        self.loops = []                 # (loop, rounds, last row) of unrolled loops
        self.setting_calls = {}         # "title", "geometry", ... -> the call that was read
        self.window_at = None           # (scope, statement) after which the window exists
        self.tree, self.src = ast.parse(code), code.split("\n")
        self.strings = string_lines(self.tree)
        for n in ast.walk(self.tree):           # `button.pack(),` is a tuple, but works like `button.pack()`
            if isinstance(n, ast.Expr) and isinstance(n.value, ast.Tuple) and len(n.value.elts) == 1:
                n.value = n.value.elts[0]
        self.registry, self.design_names = registry, set(taken)
        self.plan = Plan(own_window=_window_line(self.tree) is not None)
        self.attrs = {}                 # self.<name> -> (node, tab)
        self.placements = {}            # id(pack/grid/place statement) -> (node, parent)
        self.children = {}              # node id (None: window) -> nodes in layout order
        self.loads = _loads(self.tree)  # how often the remaining code still reads each name
        self.rebuilt = {}               # id(function) -> its new body
        self.noted = set()              # widgets already reported
        self.late = {}                  # node id -> arguments that the remaining code sets
        self.rounds = []                # unrolled statements (kept: they are looked up by id)
        self.code_packs = False         # code that stays packs widgets, so their order matters
        self.module, self.setup = [], []        # lines, or functions that return lines
        self.globals, self.ui_names = set(), set()

        body = self.tree.body
        windows = [n for n in ast.walk(self.tree) if _is_window_class(n)]
        if len(windows) > 1 or windows and windows[0] not in body:
            raise CodeSyncError(windows[-1].lineno, "only one window class, at the top level, can be moved")
        self.window = windows[0] if windows else None
        self.window_calls = _WINDOWS | {w.name for w in windows}
        self.functions = {n.name: n for n in body if isinstance(n, _FUNCTIONS)}
        self.methods = {n.name: n for w in windows for n in w.body if isinstance(n, _FUNCTIONS)}
        attributes = [n for n in ast.walk(self.tree) if isinstance(n, ast.Attribute)]
        self.attr_uses = Counter(n.attr for n in attributes)
        self.attr_sets = Counter(n.attr for n in attributes if isinstance(n.ctx, ast.Store))
        self.taken = self.design_names | set(self.attr_uses) | set(self.functions) | set(self.methods)

        sets = Counter(n.id for n in ast.walk(self.tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store))
        self.consts = {s.targets[0].id: s.value.value for block in [body] + [w.body for w in windows] for s in block
                       if isinstance(s, ast.Assign) and isinstance(s.value, ast.Constant)
                       and isinstance(s.targets[0], ast.Name) and sets[s.targets[0].id] == 1}
        changed = {n.value.id for n in ast.walk(self.tree) if isinstance(n, (ast.Attribute, ast.Subscript))
                   and isinstance(n.value, ast.Name)}
        for s in body:                          # lists nobody changes, for loops
            if isinstance(s, ast.Assign) and isinstance(s.value, (ast.List, ast.Tuple)) \
                    and isinstance(s.targets[0], ast.Name) and sets[s.targets[0].id] == 1 \
                    and s.targets[0].id not in changed and self.plain(s.value) is not None:
                self.consts[s.targets[0].id] = self.plain(s.value)

    # --- source lines ----------------------------------------------------
    def pad(self, stmt):
        return re.match(r"\s*", self.src[stmt.lineno - 1])[0]

    def first_line(self, stmt):
        """Where a statement starts, including its decorators and the comments above it."""
        line = min([stmt.lineno] + [d.lineno for d in getattr(stmt, "decorator_list", ())])
        while line > 1 and line - 1 not in self.strings and re.match(r"\s*(#|$)", self.src[line - 2]):
            line -= 1
        return line

    def text(self, first, last, old, new):
        """Source lines moved from indentation ``old`` to ``new``; string contents stay put."""
        out = []
        for i in range(first, last + 1):
            line = self.src[i - 1]
            moved = line[len(old):] if line.startswith(old) else line.lstrip()
            out.append(line if i in self.strings else new + moved if moved.strip() else "")
        return out

    def copy(self, stmt, new):
        """A statement's source, with the new body if widgets were taken out of it."""
        old, first = self.pad(stmt), self.first_line(stmt)
        if id(stmt) not in self.rebuilt:
            return self.text(first, stmt.end_lineno, old, new)
        body = self.rebuilt[id(stmt)]
        return self.text(first, self.first_line(stmt.body[0]) - 1, old, new) + [
            lambda: [new + t if t else "" for t in self.flat(body)] or [new + "    pass"]]

    @staticmethod
    def flat(parts):
        return [line for p in parts for line in (_Extractor.flat(p()) if callable(p) else [p])]

    def check_block(self, owner):
        """Line-based moving needs one statement per line."""
        end = owner.lineno if hasattr(owner, "lineno") else 0
        for s in owner.body:
            if s.lineno <= end:
                raise CodeSyncError(s.lineno, "put each statement on its own line first")
            end = s.end_lineno

    # --- values ----------------------------------------------------------
    def value(self, node):
        """A plain value, looking through constants and simple f-strings; else LookupError."""
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -self.value(node.operand)
        if isinstance(node, (ast.Tuple, ast.List)):
            return [self.value(e) for e in node.elts]
        if isinstance(node, ast.BinOp):
            a, b = self.value(node.left), self.value(node.right)
            if isinstance(node.op, ast.Add) and type(a) in (int, float, str):
                return a + b
            if type(a) in (int, float) and type(b) in (int, float) and b:
                for op, result in ((ast.Sub, a - b), (ast.Mult, a * b), (ast.FloorDiv, a // b), (ast.Mod, a % b)):
                    if isinstance(node.op, op):
                        return result
            raise LookupError
        if isinstance(node, ast.JoinedStr):
            return "".join(str(self.value(v)) for v in node.values)
        if isinstance(node, ast.FormattedValue) and node.conversion == -1 and not node.format_spec:
            return self.value(node.value)
        if isinstance(node, ast.Name) and node.id in self.consts:
            return self.consts[node.id]
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and self.window \
                and node.value.id in ("self", self.window.name) and not self.attr_sets[node.attr] \
                and node.attr in self.consts:
            return self.consts[node.attr]
        raise LookupError

    def plain(self, node):
        try:
            return self.value(node)
        except (LookupError, TypeError):
            return None

    def is_window(self, node, scope):
        return isinstance(node, ast.Name) and node.id in scope.owners

    def resolve(self, node, scope):
        """The widget an expression means, as (node, tab); (None, None) is the window."""
        if self.is_window(node, scope):
            return None, None
        if isinstance(node, ast.Name) and node.id in scope.names:
            return scope.names[node.id]
        if isinstance(node, ast.Attribute) and self.is_window(node.value, scope) and node.attr in self.attrs:
            return self.attrs[node.attr]
        if _callee(node) == "tab" and isinstance(node.func, ast.Attribute) and len(node.args) == 1:
            owner, _ = self.resolve(node.func.value, scope)
            tab = self.plain(node.args[0])
            if owner is not None and owner.type == "Tabview" and tab in owner.props["tabs"].split(", "):
                return owner, tab
        raise LookupError

    # --- one statement ---------------------------------------------------
    def block(self, body, scope):
        """The code left of a block after taking its widgets out (indented four spaces)."""
        out = []
        for i, stmt in enumerate(body):
            new = self.lift(stmt, body[i + 1:], scope)
            out += self.keep(stmt, scope, "    ") if new is None else new
        return out

    def take_function(self, node):
        """Take widgets out of a function that itself stays."""
        self.check_block(node)
        self.rebuilt[id(node)] = []             # also stops recursion
        self.rebuilt[id(node)] = self.block(node.body, _Scope(node.args.args[0].arg if node.args.args else None))

    def keep(self, stmt, scope, pad):
        for name in _bound(stmt):
            scope.names.pop(name, None)
        if isinstance(stmt, _FUNCTIONS + (ast.ClassDef,)):
            return self.copy(stmt, pad)
        calls = [n for n in ast.walk(stmt) if isinstance(n, ast.Call)]
        used = set(map(_callee, calls))         # naming a handler does not run it
        reached = [stmt] + [f for name, f in {**self.functions, **self.methods}.items()
                            if name in used and id(f) not in self.rebuilt]
        self.code_packs |= any(_callee(n) == "pack" for r in reached for n in ast.walk(r))
        if isinstance(stmt, (ast.For, ast.While, ast.If, ast.With, ast.Try)):
            if any(_callee(c).startswith("CTk") and _callee(c) not in _NOT_WIDGETS for c in calls):
                kind = "a loop" if isinstance(stmt, (ast.For, ast.While)) else "a conditional block"
                self.note(stmt, f"widgets created in {kind}")
        elif any(_callee(c) in LAYOUT_OPTIONS and ast.unparse(c.func.value) not in self.noted
                 for c in calls if isinstance(c.func, ast.Attribute)):
            self.note(stmt, "a widget the studio cannot read")
        elif any(re.search(r"(row|column)configure$|_propagate$", _callee(c)) for c in calls):
            self.note(stmt, "a layout setting the canvas does not show")
        return self.copy(stmt, pad)

    def note(self, stmt, why):
        self.plan.notes.append((stmt.lineno, why))

    def drop(self, stmt):
        self.loads = self.loads - _loads(stmt)
        return []

    def lift(self, stmt, following, scope):
        """Take a statement out of the code: the lines that replace it, or None to keep it."""
        self.stmt = stmt
        if id(stmt) in self.placements:
            node, parent = self.placements[id(stmt)]
            self.children.setdefault(parent.id if parent else None, []).append(node)
            return self.drop(stmt)
        if isinstance(stmt, ast.For):
            return self.unroll(stmt, scope)
        call = stmt.value if isinstance(stmt, (ast.Expr, ast.Assign)) else None
        if not isinstance(call, ast.Call):
            return None
        if isinstance(stmt, ast.Assign):
            if len(stmt.targets) != 1:
                return None
            target = stmt.targets[0]
            return self.lift_tab(stmt, call, scope, target) or self.lift_widget(stmt, call, following, scope, target)
        if self.lift_setting(call, scope) or self.lift_weight(call, scope) \
                or self.lift_outer_size(call, scope) or self.lift_configure(call, scope):
            return self.drop(stmt)
        if self.lift_tab(stmt, call, scope, None):
            return []
        f = call.func
        if isinstance(f, ast.Attribute) and f.attr in LAYOUT_OPTIONS and isinstance(f.value, ast.Call):
            return self.lift_widget(stmt, f.value, (), scope, None, call)       # CTkLabel(...).pack()
        if isinstance(f, ast.Attribute) and self.is_window(f.value, scope) and not call.args:
            method = self.methods.get(f.attr)           # self.create_widgets(), called only here
            if method and self.attr_uses[f.attr] == 1 and id(method) not in self.rebuilt:
                self.take_function(method)
        return None

    def lift_setting(self, call, scope):
        """title(), geometry(), the appearance and the theme are project settings."""
        name, settings = _callee(call), self.plan.settings
        if name == "__init__":
            self.window_at = self.window_at or (scope, self.stmt)
            return not call.keywords and len(call.args) <= 1            # super().__init__()
        if len(call.args) != 1 or call.keywords:
            return False
        value = self.plain(call.args[0])
        on_window = isinstance(call.func, ast.Attribute) and self.is_window(call.func.value, scope)
        size = re.fullmatch(r"(\d+)x(\d+)", str(value))
        if on_window and name == "title" and isinstance(value, str):
            settings["title"] = value
        elif on_window and name == "geometry" and size:
            settings["width"], settings["height"] = int(size[1]), int(size[2])
        elif name == "set_appearance_mode" and str(value).lower() in ("dark", "light", "system"):
            settings["appearance"] = value.lower()
        elif name == "set_default_color_theme" and value in ("blue", "green", "dark-blue"):
            settings["color_theme"] = value
        else:
            return False
        self.setting_calls[name] = call
        return True

    def lift_weight(self, call, scope):
        m = re.fullmatch(r"(?:grid_)?(column|row)configure", _callee(call))
        if not m or len(call.args) != 1 or [k.arg for k in call.keywords] != ["weight"]:
            return False
        cells, weight = self.plain(call.args[0]), self.plain(call.keywords[0].value)
        cells = cells if isinstance(cells, list) else [cells]
        try:
            node, tab = self.resolve(call.func.value, scope)
        except (LookupError, AttributeError):
            return False
        if type(weight) is not int or any(type(c) is not int for c in cells):
            return False
        weights = self.plan.weights if node is None else node.geometry.setdefault("weights", {}) if not tab \
            else node.geometry.setdefault("tab_weights", {}).setdefault(tab, {})
        weights.setdefault(m[1], {}).update({str(c): weight for c in cells})
        if node is not None:
            self.plan.origins[node.id].stmts.append(self.stmt)
        return True

    def lift_configure(self, call, scope):
        """``label.configure(text="x")`` with plain values, and ``frame.pack_propagate(False)``."""
        name = _callee(call)
        if name not in ("configure", "pack_propagate", "grid_propagate") or not isinstance(call.func, ast.Attribute):
            return False
        try:
            node, tab = self.resolve(call.func.value, scope)
            if node is None or tab:
                return False
            if name != "configure":
                if node.type not in ("Frame", "SegmentedButton") or [self.plain(a) for a in call.args] != [False]:
                    return False
                node.geometry["propagate"] = False
                self.plan.origins[node.id].stmts.append(self.stmt)
                return True
            arguments = {k.arg: k.value for k in call.keywords}
            if call.args or not arguments or set(arguments) & ({None, "width", "height"} | self.late[node.id]):
                return False
            props, extra = self.read_arguments(node.type, arguments, {}, scope)
        except (LookupError, _Stays):
            return False
        if extra or any(isinstance(v, ast.Constant) and v.value is None for v in arguments.values()):
            return False
        node.props.update(props)
        self.plan.origins[node.id].stmts.append(self.stmt)
        self.plan.origins[node.id].calls.append(call)
        return True

    def unroll(self, loop, scope):
        """Widgets made in a loop over plain values, if every one of them can be read."""
        it = loop.iter
        rows = self.plain(it)
        if isinstance(it, ast.Call) and isinstance(it.func, ast.Name) and not it.keywords:
            args = [self.plain(a) for a in it.args]
            if it.func.id == "range" and args and all(type(a) is int for a in args) and args[2:] != [0]:
                rows = range(*args)
            elif it.func.id == "enumerate" and len(args) == 1 and isinstance(args[0], list):
                rows = [[i, v] for i, v in enumerate(args[0])]
        makes_widgets = any(_callee(n) in CTK_TO_TYPE for n in ast.walk(loop))
        if not makes_widgets or not isinstance(rows, (list, range)) or not 0 < len(rows) <= 100 or loop.orelse \
                or not all(isinstance(s, (ast.Expr, ast.Assign)) for s in loop.body):
            return None

        def match(target, value):
            if isinstance(target, ast.Name):
                return {target.id: value}
            if not isinstance(target, (ast.Tuple, ast.List)) or not isinstance(value, list) \
                    or len(value) != len(target.elts):
                raise LookupError
            return {k: v for t, part in zip(target.elts, value) for k, v in match(t, part).items()}

        # try it on the side: the loop stays as it is unless all of it works
        saved = {k: copy.copy(getattr(self, k)) for k in (
            "attrs", "placements", "loads", "noted", "late", "code_packs", "taken", "globals", "ui_names", "ids")}
        origins = {k: copy.copy(o) for k, o in self.plan.origins.items()}
        for o in origins.values():
            o.stmts, o.calls = list(o.stmts), list(o.calls)
        children = {k: list(v) for k, v in self.children.items()}
        counts, names = (len(self.plan.nodes), len(self.plan.notes)), dict(scope.names)
        out, rounds = [], []
        try:
            for row in rows:
                body = [_Substitute(match(loop.target, row)).visit(copy.deepcopy(s)) for s in loop.body]
                self.rounds.append(body)
                rounds.append(body)
                for s in body:
                    self.loads += _loads(s)
                for i, s in enumerate(body):
                    new = self.lift(s, body[i + 1:], scope)
                    if new is None:
                        if any(_callee(n) in LAYOUT_OPTIONS for n in ast.walk(s)):
                            raise LookupError
                        for name in _bound(s):
                            scope.names.pop(name, None)
                        new = ["    " + ast.unparse(s)]
                    out += new
            if len(self.plan.notes) > counts[1]:
                raise LookupError
        except (LookupError, SyntaxError):
            for key, value in saved.items():
                setattr(self, key, value)
            self.children, self.plan.origins = children, origins
            del self.plan.nodes[counts[0]:], self.plan.notes[counts[1]:]
            scope.names = names
            return None
        self.drop(loop)
        self.loops.append((loop, rounds, rows[-1]))
        return out

    def lift_outer_size(self, call, scope):
        """How the studio's own exports fix the size of a ScrollableFrame."""
        owner = getattr(call.func, "value", None)
        if not isinstance(owner, ast.Attribute) or owner.attr != "_parent_frame":
            return False
        try:
            node, _ = self.resolve(owner.value, scope)
        except LookupError:
            return False
        size = {k.arg: self.plain(k.value) for k in call.keywords}
        if _callee(call) == "configure" and set(size) == {"width", "height"} and {int} == set(map(type, size.values())):
            node.geometry.update(size)
            self.plan.origins[node.id].outer = call
        elif _callee(call) != "grid_propagate":
            return False
        self.plan.origins[node.id].stmts.append(self.stmt)
        return True

    def lift_tab(self, stmt, call, scope, target):
        """``tabs.add("One")`` and ``one = tabs.add("One")``."""
        if _callee(call) != "add" or not isinstance(call.func, ast.Attribute) or len(call.args) != 1 \
                or target is not None and not isinstance(target, ast.Name):
            return None
        try:
            node, _ = self.resolve(call.func.value, scope)
        except LookupError:
            return None
        if node is None or node.type != "Tabview":
            return None
        tab = self.value(call.args[0])                  # plain: checked when the Tabview was lifted
        self.drop(stmt)
        self.plan.origins[node.id].stmts.append(stmt)
        self.plan.origins[node.id].last_tab = stmt
        if target is not None:
            scope.names[target.id] = node, tab
        return [self.replacement(scope, target, f"{node.name}.tab({tab!r})")]

    def replacement(self, scope, target, what, extra=()):
        """Keeps a variable alive, but only if the remaining code reads it."""
        name = target.id if isinstance(target, ast.Name) else None
        if name and scope.is_module:
            self.globals.add(name)
            self.ui_names.add(name)
        options = ", ".join(f"{key}={ast.unparse(value)}" for key, value in extra)

        def lines():
            out = [f"    {name} = {scope.window}.{what}"] if name and self.loads[name] > 0 else []
            return out + ([f"    {scope.window}.{what}.configure({options})"] if extra else [])
        return lines

    # --- widgets ---------------------------------------------------------
    def lift_widget(self, stmt, call, following, scope, target, layout=None):
        cls = _ctk_class(call) or (_callee(call) if _callee(call) in self.types else None)
        if cls is None or cls in _WINDOWS | _NOT_WIDGETS:
            return None
        try:
            node, parent, placed, extra = self.read_widget(call, cls, following, scope, target, layout)
        except _Stays as why:
            self.note(stmt, f"{cls}: {why}")
            self.noted.add(ast.unparse(target if target is not None else call))
            return None
        self.plan.nodes.append(node)
        self.late[node.id] = {key for key, _ in extra}
        self.plan.origins[node.id] = Origin(call, layout or placed.value, target, scope, self.late[node.id],
                                            [stmt] if placed is None else [stmt, placed], [call])
        if placed is not None:
            self.placements[id(placed)] = node, parent
        else:
            self.children.setdefault(parent.id if parent else None, []).append(node)
        if isinstance(target, ast.Name):
            scope.names[target.id] = node, None
        elif target is not None:
            self.attrs[target.attr] = node, None
        self.drop(stmt)
        for _, value in extra:
            self.loads += _loads(value)
        return [self.replacement(scope, target, node.name, extra)]

    def read_widget(self, call, cls, following, scope, target, layout):
        """(node, parent node, its layout statement, arguments that stay code), or _Stays."""
        is_attr = isinstance(target, ast.Attribute) and self.is_window(target.value, scope)
        if cls not in self.types:
            raise _Stays("not in the studio's widget library")
        if not is_attr and target is not None and not isinstance(target, ast.Name):
            raise _Stays("its name is not a plain variable")
        if is_attr and (self.attr_sets[target.attr] != 1 or target.attr in self.attrs):
            raise _Stays(f"self.{target.attr} is assigned more than once")
        if is_attr and target.attr.startswith("__"):
            raise _Stays("its name is private")

        arguments = {k.arg: k.value for k in call.keywords}
        master = call.args[0] if call.args else arguments.pop("master", None)
        if master is None or len(call.args) > 1 or None in arguments:
            raise _Stays("its arguments are not written as name=value")
        try:
            parent, tab = self.resolve(master, scope)
        except LookupError:
            raise _Stays("its parent stays in the code") from None
        if parent is not None and parent.type != "Frame" and parent.type != "ScrollableFrame" and not tab:
            raise _Stays("its parent cannot hold widgets")

        placed = None
        if layout is None:
            placed = self.find_layout(target, following)
            layout = placed.value
        geometry = self.read_layout(layout)
        if tab:
            geometry["slot"] = tab
        kind = self.types[cls]
        props, extra = self.read_arguments(kind, arguments, geometry, scope)
        if kind == "Tabview":
            props["tabs"] = ", ".join(self.read_tabs(target, following))

        if is_attr and target.attr in self.design_names:
            raise CodeSyncError(call.lineno, f"the design already has a widget named '{target.attr}'")
        name = target.attr if is_attr else safe_identifier(
            target.id if target is not None else f"{kind.lower()}_1", self.taken)
        at = f"src{call.lineno}_{call.col_offset}"
        self.ids[at] += 1                               # several, if made in a loop
        node = new_node(kind, name, parent.id if parent else None, props=props, geometry=geometry,
                        id=f"{at}_{self.ids[at]}" if self.link else None)
        return node, parent, placed, extra

    def find_layout(self, target, following):
        """The pack/grid/place statement for a widget, in the same block."""
        for s in following:
            call = getattr(s, "value", None)
            if isinstance(s, ast.Expr) and _callee(call) in LAYOUT_OPTIONS and isinstance(call.func, ast.Attribute) \
                    and ast.unparse(call.func.value) == ast.unparse(target):
                return s
            if isinstance(target, ast.Name) and target.id in _bound(s):
                break
        raise _Stays("no pack, grid or place call follows in the same block")

    def read_layout(self, call):
        manager = call.func.attr
        options = {k.arg: self.plain(k.value) for k in call.keywords}
        own = {"grid": ("row", "column"), "place": ("x", "y")}.get(manager, ())
        if call.args or None in options or None in options.values() or manager == "grid" and "row" not in options \
                or set(options) - set(own) - LAYOUT_OPTIONS[manager] \
                or any(type(options.get(k, 0)) not in (int, float) for k in own):
            self.code_packs |= manager == "pack"
            raise _Stays(f"its {manager}() call is not made of plain values")
        if manager == "pack" and self.code_packs:
            raise _Stays("it is packed after widgets that stay in the code")
        geometry = {"manager": manager, "x": 0, "y": 0}
        geometry.update({k: int(options.pop(k, 0)) for k in own})
        if options or manager != "place":
            geometry["options"] = options
        return geometry

    def read_arguments(self, kind, arguments, geometry, scope):
        cls = getattr(ctk, self.registry.get_spec(kind)["ctk_class"])
        signature = inspect.signature(cls.__init__).parameters
        size = {k: signature[k].default for k in ("width", "height")}
        if kind in ("Slider", "ProgressBar"):           # their default depends on the direction
            long, thin = 200, 16 if kind == "Slider" else 8
            vertical = self.plain(arguments.get("orientation")) == "vertical"
            size = {"width": thin if vertical else long, "height": long if vertical else thin}
        if kind == "FileUpload":
            size = dict(zip(("width", "height"), self.registry.get_spec(kind)["default_size"]))
        props, extra = {}, []
        for key, node in arguments.items():
            value = self.plain(node)
            handler = self.handler(node, scope) if key == "command" else None
            font = self.read_font(node) if key == "font" else None
            if handler:
                props["command"] = handler
            elif font:
                props.update(font)
            elif key in size and type(value) in (int, float):
                size[key] = int(value)
            elif key == "values" and isinstance(value, list) and value and all(
                    isinstance(v, str) and v and v == v.strip() and "," not in v for v in value):
                props[key] = ", ".join(value)
            elif key.endswith("_color") and isinstance(value, list) and list(map(type, value)) == [str, str]:
                props[key] = value                      # (light mode, dark mode)
            elif isinstance(node, ast.Constant) and node.value is None:
                continue                                # None means "the default"
            elif key not in ("values", "width", "height", "tabs") and (
                    type(value) in (int, float, bool) or isinstance(value, str) and (value or key == "text")):
                props[key] = value
            elif key in _CONSTRUCTOR_ONLY:
                raise _Stays(f"'{key}' is not a plain value")
            else:
                extra.append((key, node))
        if kind == "ScrollableFrame":                   # CTk's size is the inside, the studio's the outside
            edge = props.get("corner_radius", 6) + props.get("border_width", 0)
            across, along = ("height", "width") if props.get("orientation") == "horizontal" else ("width", "height")
            size[across] += 16 + edge                   # the scrollbar, which is at least 200 long
            size[along] = max(size[along], 200) + 2 * edge
            size["height"] += 28 + 2 * edge if props.get("label_text") else 0
        geometry.update(size)
        return props, extra

    def handler(self, node, scope):
        if isinstance(node, ast.Attribute) and self.is_window(node.value, scope):
            return node.attr if node.attr not in self.attrs and not self.attr_sets[node.attr] else None
        return node.id if isinstance(node, ast.Name) and node.id in self.functions else None

    def read_font(self, node):
        keys = ("family", "size", "weight")
        if _callee(node) == "CTkFont":
            parts = dict(zip(keys, map(self.plain, node.args)))
            parts.update({k.arg: self.plain(k.value) for k in node.keywords})
        else:
            value = self.plain(node)
            parts = dict(zip(keys, value)) if isinstance(value, list) and 2 <= len(value) <= 3 else {}
        kinds = {"family": str, "size": int, "weight": str}
        if any(type(v) is not kinds.get(k) or not v for k, v in parts.items()) \
                or parts.get("weight", "bold") not in ("bold", "normal"):
            return None
        return {f"font_{k}": v for k, v in parts.items()}

    def read_tabs(self, target, following):
        key = ast.unparse(target) if target is not None else None
        here = [getattr(s, "value", None) for s in following]
        tabs = [self.plain(n.args[0]) if n in here and len(n.args) == 1 else None for n in ast.walk(self.tree)
                if _callee(n) == "add" and isinstance(n.func, ast.Attribute) and ast.unparse(n.func.value) == key]
        if not tabs or any(not isinstance(t, str) or not t or t != t.strip() or "," in t for t in tabs):
            raise _Stays("its tabs are not added with plain names in the same block")
        return tabs

    # --- the whole program -----------------------------------------------
    def run(self):
        scope = _Scope(None, is_module=True)
        if not self.plan.own_window:                    # a fragment: its window is the design's
            scope.owners = _FRAGMENT_OWNERS - {name for s in self.tree.body for name in _bound(s)}
            self.ui_names = set(scope.owners)
            if "setup" in self.functions:
                self.take_function(self.functions["setup"])
        self.startup(self.tree, scope)
        trailing = self.tree.body[-1].end_lineno + 1 if self.tree.body else 1
        self.module += self.src[trailing - 1:]

        setup, module = self.flat(self.setup), self.flat(self.module)
        if self.window and self.window.name != "App" and self.loads[self.window.name] > 0:
            setup.insert(0, f"    {self.window.name} = type(self)")
            self.globals.add(self.window.name)
        if any(t.strip() for t in setup):
            assigned = sorted(g for g in self.globals if re.search(rf"(?<![.\w]){g}\b", "\n".join(setup)))
            if assigned:
                setup.insert(0, f"    global {', '.join(assigned)}")
            at = next((i for i, t in enumerate(module) if re.match(r"def setup\(", t)), None)
            if at is None:
                module = "\n".join(module).rstrip().split("\n") + ["", "", "def setup(self):"] + setup
            else:                                       # before what the user's own setup does
                module[at:at] = ["def _before_setup(self):"] + setup + ["", ""]
                at = module.index("def _before_setup(self):") + len(setup) + 3
                module.insert(at + 1, "    self._before_setup()")
        self.plan.code = "\n".join(module).strip("\n") + "\n" if any(t.strip() for t in module) else ""
        for node in self.plan.nodes:                    # pack depends on the layout order
            node.children = [c.id for c in self.children.get(node.id, ())]
        self.plan.top = self.children.get(None, [])
        if self.plan.own_window and "width" not in self.plan.settings:
            self.plan.notes.append((_window_line(self.tree), "no plain geometry(\"WxH\"): the project's window size is used"))
        self.plan.notes.sort()
        ast.parse(self.plan.code)                       # never hand back broken code
        return self.plan

    def startup(self, owner, scope):
        """Sort the statements that run at start-up into module code and setup()."""
        self.check_block(owner)
        for i, stmt in enumerate(owner.body):
            call = getattr(stmt, "value", None)
            if stmt is self.window:
                self.take_class(stmt)
            elif scope.is_module and isinstance(stmt, _IMPORTS):
                if getattr(stmt, "module", "") != "generated_ui":
                    self.module += self.copy(stmt, "")
            elif scope.is_module and isinstance(stmt, _FUNCTIONS) and stmt.name == "build_ui" and stmt.args.args:
                if not self.window:                     # else it was taken with the class
                    self.inline(stmt, "self")
            elif self.is_main(stmt):                    # def main(): app = CTk() ... app.mainloop()
                self.startup(stmt, _Scope(None))
            elif scope.is_module and isinstance(stmt, _FUNCTIONS + (ast.ClassDef,)):
                self.module += self.copy(stmt, "")
            elif scope.is_module and _is_main_guard(stmt) and self.plan.own_window:
                self.startup(stmt, scope)
            elif _callee(call) in self.window_calls and isinstance(stmt, ast.Assign):
                self.take_window(stmt, scope)
            elif _callee(call) == "mainloop" or _callee(call) in self.window_calls \
                    or isinstance(call, ast.Call) and self.is_main(self.functions.get(_callee(call))):
                self.drop(stmt)
            else:
                new = self.lift(stmt, owner.body[i + 1:], scope)
                if new is not None:
                    self.setup += new
                elif self.needs_ui(stmt, scope):
                    if scope.is_module:
                        self.ui_names |= _bound(stmt)
                        self.globals |= _bound(stmt)
                    if not self.plan.own_window:        # a fragment's `app` is self in setup
                        self.setup += [f"    {name} = self" for name in sorted(set(_loads(stmt)) & scope.owners - {"self"})]
                    self.setup += self.keep(stmt, scope, "    ")
                else:
                    self.module += self.keep(stmt, scope, "")

    def needs_ui(self, stmt, scope):
        """Plain variables stay global; what uses the window must wait until it exists."""
        if not scope.is_module:
            return True
        used = set(_loads(stmt))
        toolkit = {name for s in self.tree.body if isinstance(s, _IMPORTS) and "tkinter" in ast.unparse(s)
                   for name in _bound(s)} | {"ctk"}
        is_variable = isinstance(stmt, (ast.Assign, ast.AnnAssign))
        if used & self.ui_names:
            return True
        return self.plan.own_window and bool(self.ui_names) and (
            not is_variable or bool(used & (toolkit | set(self.functions))))

    def is_main(self, node):
        return isinstance(node, ast.FunctionDef) and not node.args.args and any(
            _callee(getattr(s, "value", None)) in self.window_calls for s in node.body)

    def take_window(self, stmt, scope):
        name, call = stmt.targets[0], stmt.value
        if not isinstance(name, ast.Name) or scope.owners or call.args:
            raise CodeSyncError(stmt.lineno, "only one window, kept in a plain variable, can be moved")
        scope.owners.add(name.id)
        scope.window = name.id if self.link else scope.window
        self.window_at = scope, stmt
        self.drop(stmt)
        if scope.is_module:
            self.ui_names.add(name.id)
            self.globals.add(name.id)
        self.setup.append(lambda: [f"    {name.id} = self"] if self.loads[name.id] > 0 else [])
        if call.keywords:
            self.setup.append(f"    self.configure({', '.join(ast.unparse(k) for k in call.keywords)})")

    def take_class(self, cls):
        """Methods become functions that take self, and __init__ becomes setup()."""
        self.check_block(cls)
        self.loads = self.loads - Counter(n.id for b in cls.bases for n in ast.walk(b) if isinstance(n, ast.Name))
        init = self.methods.get("__init__")
        if init:
            a = init.args
            if len(a.args) != 1 or a.vararg or a.kwarg or a.kwonlyargs:
                raise CodeSyncError(init.lineno, "a window whose __init__ takes arguments cannot be moved")
            self.check_block(init)
            owner = a.args[0].arg
            scope = _Scope(owner)
            if owner != "self":
                self.setup.append(f"    {owner} = self")
            for i, stmt in enumerate(init.body):
                text = ast.unparse(stmt)
                if text == "build_ui(self)" and "build_ui" in self.functions:
                    self.inline(self.functions["build_ui"], owner)
                elif text.startswith("if hasattr(self, 'setup')") or text in ("self.setup()", "build_ui(self)"):
                    self.drop(stmt)                     # the generated app does this
                else:
                    new = self.lift(stmt, init.body[i + 1:], scope)
                    self.setup += self.keep(stmt, scope, "    ") if new is None else new
        for stmt in cls.body:
            if stmt is not init and not isinstance(stmt, ast.Pass):
                self.module += self.copy(stmt, "")

    def inline(self, function, owner):
        """The studio's own build_ui(app): its widgets, and any code it still needs."""
        self.check_block(function)
        param = function.args.args[0].arg
        body = [s for s in function.body
                if not (isinstance(s, ast.Pass) or isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
        rest = self.block(body, _Scope(param))
        self.setup.append(lambda: ([f"    {param} = {owner}"] if self.flat(rest) and param != owner else []) + rest)


def extract(code: str, registry, taken=()) -> Plan:
    """Plan moving the widgets in ``code`` into a design that already uses the names ``taken``.

    Raises SyntaxError, or CodeSyncError (which has a line) if the code cannot be taken apart.
    """
    return _Extractor(code, registry, taken).run()
