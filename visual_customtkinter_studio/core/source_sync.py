"""Keep an imported program's own source, and write visual edits into it.

The design is only a view of the program. ``render`` reads ``model.source`` again
(it is never executed), compares the widgets found there with the design, and
changes just the text that differs: one argument, one layout call, one statement.
Everything else stays as it is, character for character.

The result is checked by reading it once more: it must give exactly the design.
A change that cannot be written that way raises CodeSyncError and is refused, so
code is never lost or guessed.
"""
from __future__ import annotations

import ast
import copy
import tkinter

from visual_customtkinter_studio.core.code_generator import (
    _component_source, _format_value, _kwargs_for, _layout_options, _ordered_nodes, command_ident, node_lines,
    safe_identifier)
from visual_customtkinter_studio.core.code_sync import (
    _FUNCTIONS, _IMPORTS, CodeSyncError, _bound, _callee, _Extractor, _is_window_class)
from visual_customtkinter_studio.core.project_model import ProjectModel

_SETTINGS = {"title": "title", "width": "geometry", "height": "geometry",
             "appearance": "set_appearance_mode", "color_theme": "set_default_color_theme"}


def read(code, registry):
    """(plan, extractor) for a complete program. Raises SyntaxError or CodeSyncError."""
    extractor = _Extractor(code, registry, (), link=True)
    plan = extractor.run()
    if not plan.own_window:
        raise CodeSyncError(1, "the program no longer creates its window")
    return plan, extractor


def can_keep(code) -> bool:
    """False for an app.py whose widgets are in a generated_ui.py next to it."""
    return not any(isinstance(n, ast.ImportFrom) and n.module == "generated_ui" for n in ast.walk(ast.parse(code)))


def with_start(code) -> str:
    """A window class that nothing starts gets the usual last lines."""
    tree = ast.parse(code)
    window = next((n for n in tree.body if _is_window_class(n)), None)
    if window is None or any(_callee(n) in ("mainloop", window.name) for n in ast.walk(tree)):
        return code
    return code.rstrip() + f'\n\n\nif __name__ == "__main__":\n    app = {window.name}()\n    app.mainloop()\n'


def load(model, code, registry, start=True):
    """Make ``model`` a view of the program ``code``."""
    code = with_start(code) if start else code
    plan, _ = read(code, registry)
    with model.batch():
        for child in list(model.get(model.root_id).children):
            model.remove(child)
        model.get(model.root_id).geometry.pop("weights", None)
        model.settings = dict(ProjectModel().settings)
        plan.apply_to(model)
        model.source = model.linked = model.custom_code = code
    return plan


def update(model, registry):
    """Write the design's changes into the program shown in Custom Code."""
    if model.source is not None:
        model.linked = model.custom_code = render(model, registry)


def is_current(model, registry) -> bool:
    """False if the program was edited as text and the design does not show that yet."""
    if model.source is None:
        return True
    if model.linked is None:                    # just opened
        try:
            model.linked = render(model, registry)
        except (SyntaxError, CodeSyncError):
            model.linked = ""                   # the text decides
    return model.custom_code == model.linked


def render(model, registry) -> str:
    """The program with the design's changes."""
    patch = _Patch(model, registry)
    patch.change_widgets()
    patch.change_settings()
    result = patch.text()
    if result != model.source:
        patch.check(result)
    if patch.add_widgets():
        result = patch.text()
        ast.parse(result)
    return result


def _expr(text):
    return ast.parse(text, mode="eval").body


def _props(node):
    """Arguments as code, by name; what is empty is not passed."""
    return dict(part.split("=", 1) for part in _kwargs_for(node))


class _Patch:
    def __init__(self, model, registry):
        self.model, self.registry = model, registry
        self.src = model.source.encode("utf-8")         # ast counts columns in bytes
        self.plan, self.ex = read(model.source, registry)
        self.old = {n.id: n for n in self.plan.nodes}
        self.starts = [0]
        for line in self.src.split(b"\n"):
            self.starts.append(self.starts[-1] + len(line) + 1)
        self.edits = []                 # (start, end, text)
        self.arguments = {}             # id(call) -> (call, {name: code or None})
        self.rounds = {}                # id(any node of an unrolled round) -> (loop index, its statement list)
        for i, (_, rounds, _) in enumerate(self.ex.loops):
            for body in rounds:
                for stmt in body:
                    for n in ast.walk(stmt):
                        self.rounds[id(n)] = i, body
        self.open_loops = set()         # loops that must be written out
        self.deleted = set()            # id(statement)
        self.needs_ctk = False

    # --- text ------------------------------------------------------------
    def at(self, line, column):
        return self.starts[line - 1] + column

    def start(self, node):
        return self.at(node.lineno, node.col_offset)

    def end(self, node):
        return self.at(node.end_lineno, node.end_col_offset)

    def indent(self, stmt):
        line = self.src[self.starts[stmt.lineno - 1]:]
        return line[:len(line) - len(line.lstrip(b" \t"))].decode()

    def refuse(self, node, why):
        raise CodeSyncError(getattr(node, "lineno", 1), why)

    def set_argument(self, call, name, code):
        self.arguments.setdefault(id(call), (call, {}))[1][name] = code
        self.touch(call)

    def touch(self, node):
        if id(node) in self.rounds:
            self.open_loops.add(self.rounds[id(node)][0])

    def insert_after(self, stmt, lines):
        if id(stmt) in self.rounds:
            body = self.rounds[id(stmt)][1]
            at = next(i for i, s in enumerate(body) if s is stmt) + 1
            body[at:at] = ast.parse("\n".join(lines)).body
            self.touch(stmt)
            return
        at, pad = self.starts[stmt.end_lineno], self.indent(stmt)
        text = "".join(pad + line + "\n" if line else "\n" for line in lines)
        if at > len(self.src):                          # the last line has no line break
            at, text = len(self.src), "\n" + text
        self.edits.append((at, at, text))

    def text(self):
        edits = list(self.edits)
        for call, changes in self.arguments.values():
            if id(call) in self.rounds:
                self.change_call(call, changes)
            else:
                edits += self.argument_edits(call, changes)
        for i in self.open_loops:
            edits.append(self.written_out(*self.ex.loops[i]))
        edits += self.deletions()
        out, position = [], 0
        for start, end, new in sorted(edits, key=lambda e: e[:2]):      # stable: insertions keep their order
            if start < position:
                raise CodeSyncError(self.src[:start].count(b"\n") + 1, "this change overlaps another one; change the code instead")
            out += [self.src[position:start], new.encode("utf-8")]
            position = end
        return b"".join(out + [self.src[position:]]).decode("utf-8")

    @staticmethod
    def change_call(call, changes):
        for name, code in changes.items():
            call.keywords = [k for k in call.keywords if k.arg != name or code is not None]
            found = [k for k in call.keywords if k.arg == name]
            if found:
                found[0].value = _expr(code)
            elif code is not None:
                call.keywords.append(ast.keyword(name, _expr(code)))

    def argument_edits(self, call, changes):
        """Replace, insert or remove arguments, leaving the others untouched."""
        present = {k.arg: i for i, k in enumerate(call.keywords)}
        edits, new = [], ""
        for name, code in changes.items():
            if name in present and code is not None:
                value = call.keywords[present[name]].value
                edits.append((self.start(value), self.end(value), code))
            elif name in present:
                if present[name] + 1 == len(call.keywords):
                    return self.whole_call(call, changes)
                edits.append((self.start(call.keywords[present[name]]),
                              self.start(call.keywords[present[name] + 1]), ""))
            elif code is not None:
                new += f"{name}={code}, "
        if new and call.keywords:
            at = self.start(call.keywords[0])
            edits.insert(0, (at, at, new))
        elif new:
            after = self.end(call.args[-1] if call.args else call.func)
            rest = self.src[after:self.end(call) - 1].strip()
            if rest not in ((b"", b",") if call.args else (b"(",)):
                return self.whole_call(call, changes)
            at = self.end(call) - 1
            edits.append((at, at, (", " if call.args and not rest else " " if rest == b"," else "") + new[:-2]))
        return edits

    def whole_call(self, call, changes):
        call = copy.deepcopy(call)
        self.change_call(call, changes)
        return [(self.start(call), self.end(call), ast.unparse(call))]

    def written_out(self, loop, rounds, last):
        """An unrolled loop as separate statements, so that one of its widgets can differ."""
        pad = self.indent(loop)
        lines = [line for body in rounds for s in body if id(s) not in self.deleted
                 for line in ast.unparse(s).split("\n")]
        names = _bound(ast.Assign([loop.target], ast.Constant(0)))
        if any(isinstance(n, ast.Name) and n.id in names and not loop.lineno <= n.lineno <= loop.end_lineno
               for n in ast.walk(self.ex.tree)):
            lines.append(f"{ast.unparse(loop.target)} = {last!r}")
        text = ("\n" + pad).join(lines or ["pass"])
        return self.start(loop), self.end(loop), text

    def deletions(self):
        edits = []
        for owner in ast.walk(self.ex.tree):
            for block in (getattr(owner, name, None) for name in ("body", "orelse", "finalbody")):
                gone = [s for s in block if id(s) in self.deleted] if isinstance(block, list) else []
                for s in gone:
                    keep = "pass" if len(gone) == len(block) and s is gone[0] else ""
                    first, last = self.starts[s.lineno - 1], min(self.starts[s.end_lineno], len(self.src))
                    edits.append((first, last, f"{self.indent(s)}{keep}\n" if keep else ""))
        return edits

    # --- widgets that exist in the source --------------------------------
    def change_widgets(self):
        gone = [i for i in self.old if i not in self.model.nodes]
        for node_id in gone:
            for stmt in self.plan.origins[node_id].stmts:
                self.deleted.add(id(stmt))
                self.touch(stmt)
        for node_id in gone:
            self.check_unused(self.plan.origins[node_id])
        for node_id, old in self.old.items():
            if node_id in self.model.nodes:
                self.change_widget(old, self.model.nodes[node_id], self.plan.origins[node_id])

    def check_unused(self, origin):
        """A widget may only go if no other code needs it."""
        target = origin.target
        if target is None:
            return
        removed = {id(n) for s in self.removed_statements() for n in ast.walk(s)}
        if isinstance(target, ast.Attribute):
            uses = [n for n in ast.walk(self.ex.tree) if isinstance(n, ast.Attribute) and n.attr == target.attr]
        else:
            owner = self.function_of(target)
            same = [n for n in ast.walk(owner) if isinstance(n, ast.Name) and n.id == target.id]
            sets = [n.lineno for n in same if isinstance(n.ctx, ast.Store)]
            later = min((line for line in sets if line > target.lineno), default=None)
            earlier = any(line < target.lineno for line in sets)
            uses = [n for n in same if isinstance(n.ctx, ast.Load) and (later is None or n.lineno < later)
                    and (n.lineno > target.lineno or not earlier)]
        if id(target) in self.rounds:                   # the loop itself is replaced by its rounds
            index, body = self.rounds[id(target)]
            loop = self.ex.loops[index][0]
            uses = [n for n in uses if not loop.lineno <= n.lineno <= loop.end_lineno]
            uses += [n for s in body for n in ast.walk(s) if isinstance(n, ast.Name) and n.id == getattr(target, "id", None)]
        uses = [n for n in uses if id(n) not in removed]
        if uses:
            self.refuse(uses[0], f"your code still uses '{ast.unparse(target)}' here; remove that first")

    def removed_statements(self):
        return [s for i in self.old if i not in self.model.nodes for s in self.plan.origins[i].stmts]

    def function_of(self, node):
        inside = [f for f in ast.walk(self.ex.tree) if isinstance(f, _FUNCTIONS) and f.lineno <= node.lineno <= f.end_lineno]
        return max(inside, key=lambda f: f.lineno, default=self.ex.tree)

    def change_widget(self, old, new, origin):
        if new.name != old.name and origin.target is not None:
            self.refuse(origin.call, f"'{old.name}' is a name in your code; rename it there")
        self.change_parent(old, new, origin)
        self.change_props(old, new, origin)
        self.change_size(old, new, origin)
        self.change_layout(old, new, origin)
        if new.geometry.get("propagate") is False and old.geometry.get("propagate") is not False:
            ref = self.reference(origin, origin)
            stmt = origin.stmts[min(1, len(origin.stmts) - 1)]
            self.insert_after(stmt, [f"{ref}.pack_propagate(False)", f"{ref}.grid_propagate(False)"])

    def reference(self, origin, user):
        """How code in the scope of ``user`` writes the widget of ``origin``."""
        if isinstance(origin.target, ast.Attribute):
            return f"{user.scope.window}.{origin.target.attr}"
        if origin.target is None or origin.scope is not user.scope:
            self.refuse(origin.call, "this widget has no name that can be used there; give it one in your code")
        return origin.target.id

    def parent_reference(self, node, user):
        if node.parent_id == self.model.root_id:
            return user.scope.window
        if node.parent_id not in self.old:
            self.refuse(user.call, "a widget from your code cannot move into a new container; create the container in the code")
        ref, slot = self.reference(self.plan.origins[node.parent_id], user), node.geometry.get("slot")
        return f"{ref}.tab({slot!r})" if slot and self.model.get(node.parent_id).type == "Tabview" else ref

    def change_parent(self, old, new, origin):
        was = old.parent_id or self.model.root_id
        if was == new.parent_id and old.geometry.get("slot") == new.geometry.get("slot"):
            return
        call, ref = origin.call, self.parent_reference(new, origin)
        if not call.args:
            self.set_argument(call, "master", ref)
        elif id(call) in self.rounds:
            call.args[0] = _expr(ref)
            self.touch(origin.stmts[0])
        else:
            self.edits.append((self.start(call.args[0]), self.end(call.args[0]), ref))

    def change_props(self, old, new, origin):
        before, after = _props(old), _props(new)
        for key in sorted(set(before) | set(after)):
            if before.get(key) == after.get(key):
                continue
            code = after.get(key)
            if key == "command" and code:
                code = self.command(command_ident(new.props["command"]), origin.scope, origin.call)
            if key == "font":
                if "font" in origin.late:
                    self.refuse(origin.call, "this font uses options the studio does not have; change it in your code")
                self.needs_ctk = self.needs_ctk or code is not None
            holders = [c for c in origin.calls if any(k.arg == key for k in c.keywords)]
            if code is None:
                for call in holders:
                    if len(call.keywords) == 1 and call is not origin.call:
                        stmt = next(s for s in origin.stmts if getattr(s, "value", None) is call)
                        self.deleted.add(id(stmt))
                        self.touch(stmt)
                    else:
                        self.set_argument(call, key, None)
            else:
                self.set_argument(holders[-1] if holders else origin.call, key, code)
        if old.type == "Tabview" and old.props.get("tabs") != new.props.get("tabs"):
            tabs = [[t.strip() for t in str(n.props.get("tabs", "")).split(",") if t.strip()] for n in (old, new)]
            if tabs[1][:len(tabs[0])] != tabs[0]:
                self.refuse(origin.last_tab, "tabs your code creates can only be renamed or removed in the code")
            ref = self.reference(origin, origin)
            self.insert_after(origin.last_tab, [f"{ref}.add({t!r})" for t in tabs[1][len(tabs[0]):]])

    def command(self, name, scope, at):
        function = self.ex.functions.get(name)
        if name in self.ex.methods or function is None and hasattr(tkinter.Tk, name):
            return f"{scope.window}.{name}"
        if function is None or scope.is_module and function.lineno > at.lineno:
            self.refuse(at, f"write the function '{name}' in your code first" + (", above this line" if function else ""))
        return name

    def change_size(self, old, new, origin):
        for key in ("width", "height"):
            size = int(new.geometry[key])
            change = size - int(old.geometry[key])
            if not change:
                continue
            if origin.outer is not None:
                self.set_argument(origin.outer, key, str(size))
            elif old.type == "ScrollableFrame":         # CTk's size is the inside
                given = next((self.ex.plain(k.value) for k in origin.call.keywords if k.arg == key), None)
                size = int(200 if given is None else given) + change
            self.set_argument(origin.call, key, str(size))

    def change_layout(self, old, new, origin):
        call = origin.layout
        a, b = old.geometry, new.geometry
        manager = b.get("manager", "place")
        same = manager == a["manager"] and _layout_options(a, manager) == _layout_options(b, manager)
        own = {"place": ("x", "y"), "grid": ("row", "column")}.get(manager, ())
        if same:
            for key in own:
                if int(a.get(key, 0)) != int(b.get(key, 0)):
                    self.set_argument(call, key, str(int(b.get(key, 0))))
            return
        arguments = "".join(f", {key}={int(b.get(key, 0))}" for key in own) + _layout_options(b, manager)
        if id(call) in self.rounds:
            call.func.attr, call.keywords = manager, _expr(f"f({arguments[2:]})").keywords
            self.touch(call)
            return
        start = self.end(call.func.value)
        if not self.src[start:].lstrip().startswith(b"."):
            self.refuse(call, "this layout call is written in a way the studio cannot change")
        self.edits.append((start, self.end(call), f".{manager}({arguments[2:]})"))

    # --- settings --------------------------------------------------------
    def change_settings(self):
        now = self.model.settings
        before = {**ProjectModel().settings, **self.plan.settings}
        done = set()
        for key, function in _SETTINGS.items():
            if now.get(key, before[key]) == before[key] or function in done:
                continue
            done.add(function)
            value = f"\"{int(now['width'])}x{int(now['height'])}\"" if function == "geometry" else repr(str(now[key]))
            call = self.ex.setting_calls.get(function)
            if call is not None:
                self.edits.append((self.start(call.args[0]), self.end(call.args[0]), value))
                continue
            on_window = not function.startswith("set_")
            other = next((n for n in ast.walk(self.ex.tree) if _callee(n) == function and (
                not on_window or isinstance(getattr(n.func, "value", None), ast.Name))), None)
            if other is not None:
                self.refuse(other, f"your code sets this with {function}(); change it there")
            if self.ex.window_at is None:
                self.refuse(None, "the studio cannot see where your code creates the window")
            scope, stmt = self.ex.window_at
            self.needs_ctk |= not on_window
            self.insert_after(stmt, [f"{scope.window if on_window else 'ctk'}.{function}({value})"])

    # --- the check -------------------------------------------------------
    def check(self, result):
        """Reading the changed program must give the design (without the added widgets)."""
        kept = [(self.model.nodes[i], self.plan.origins[i]) for i in self.old if i in self.model.nodes]
        try:
            plan, _ = read(result, self.registry)
        except SyntaxError as e:
            raise CodeSyncError(e.lineno or 1, "this change cannot be written into your code safely") from e
        wanted = self.describe([n for n, _ in kept], self.model.root_id)
        found = self.describe(plan.nodes, None)
        for (_, origin), a, b in zip(kept, wanted, found):
            if a != b:
                self.refuse(origin.call, "this change cannot be written into your code safely; change the code here")
        settings = {**ProjectModel().settings, **plan.settings}
        if len(wanted) != len(found) or any(settings[k] != self.model.settings.get(k, settings[k]) for k in _SETTINGS):
            raise CodeSyncError(1, "this change cannot be written into your code safely")

    def describe(self, nodes, root):
        """What the canvas shows of each widget, in creation order."""
        index = {n.id: i for i, n in enumerate(nodes)}
        return [(n.type, index.get(n.parent_id) if n.parent_id != root else None, n.geometry.get("slot"),
                 int(n.geometry["width"]), int(n.geometry["height"]), _props(n),
                 sorted(node_lines(n, "w", "p", "", self.registry)[1:])) for n in nodes]

    # --- new widgets -----------------------------------------------------
    def add_widgets(self) -> bool:
        new = [n for n in _ordered_nodes(self.model) if n.id not in self.old]
        taken = {n.attr for n in ast.walk(self.ex.tree) if isinstance(n, ast.Attribute)}
        taken |= {n.name for n in self.old.values()} | set(self.ex.methods) | set(dir(tkinter.Tk))
        names, places = {}, {}
        for node in new:
            names[node.id] = name = safe_identifier(node.name, taken)
            taken |= {name + s for s in ("_entry", "_button", "_files")} | {"browse_" + name}
            if node.parent_id in names:
                scope, stmt = places[node.parent_id]
                parent, slot = f"app.{names[node.parent_id]}", node.geometry.get("slot")
                if self.model.get(node.parent_id).type == "Tabview":
                    from visual_customtkinter_studio.widgets.composite import tab_names
                    tabs = tab_names(self.model.get(node.parent_id))
                    parent += f".tab({slot if slot in tabs else tabs[0]!r})"
            else:
                scope, stmt, parent = self.place_for(node)
            places[node.id] = scope, stmt
            lines = node_lines(node, name, "_parent_" if parent[:4] != "app." else parent, "", self.registry)
            self.insert_after(stmt, self.adapt(lines, node, scope, stmt, parent))
        if new:
            self.needs_ctk = True
        return self.add_imports(new) or bool(new)

    def place_for(self, node):
        """Where a new widget is created: after the last one in the same container."""
        parent = self.plan.origins.get(node.parent_id)
        family = [i for i, n in self.old.items() if (n.parent_id or self.model.root_id) == node.parent_id]
        origins = [self.plan.origins[i] for i in family] + ([parent] if parent else [])
        if parent is not None and isinstance(parent.target, ast.Name):
            origins = [o for o in origins if o.scope is parent.scope]
        spots = []
        for o in origins:
            for s in o.stmts:
                if id(s) in self.rounds:
                    if o is parent:
                        self.refuse(o.call, "a widget made in a loop cannot hold new widgets; add them in your code")
                    s = self.ex.loops[self.rounds[id(s)][0]][0]
                spots.append((o, s))
        if spots:
            origin, stmt = max(spots, key=lambda spot: spot[1].end_lineno)
            if parent is None:
                return origin.scope, stmt, origin.scope.window
            return origin.scope, stmt, self.parent_reference(node, origin)
        if self.ex.window_at is None:
            self.refuse(None, "the studio cannot see where your code creates the window")
        scope, stmt = self.ex.window_at
        return scope, stmt, scope.window

    def adapt(self, lines, node, scope, stmt, parent):
        """Generated lines use `app`; here the window has the name the program gave it."""
        text = "\n".join(lines)
        command = command_ident(node.props.get("command"))
        patch, edits = text.encode("utf-8"), []
        starts = [0]
        for line in patch.split(b"\n"):
            starts.append(starts[-1] + len(line) + 1)
        tree = ast.parse(text)
        handlers = {id(k.value) for n in ast.walk(tree) if isinstance(n, ast.Call) for k in n.keywords
                    if k.arg == "command" and command and ast.unparse(k.value) == f"app.{command}"}
        skip = set()
        for n in ast.walk(tree):
            new = None
            if id(n) in handlers:
                new = self.command(command, scope, stmt)
                skip.add(id(n.value))
            elif isinstance(n, ast.Name) and id(n) not in skip:
                new = {"app": scope.window, "_parent_": parent}.get(n.id)
            if new is not None:
                edits.append((starts[n.lineno - 1] + n.col_offset, starts[n.end_lineno - 1] + n.end_col_offset, new))
        for start, end, new in sorted(edits, reverse=True):
            patch = patch[:start] + new.encode("utf-8") + patch[end:]
        return patch.decode("utf-8").split("\n")

    def add_imports(self, new) -> bool:
        """`ctk`, and the FileUpload class, if the new code needs them and they are missing."""
        body = self.ex.tree.body
        lines = []
        if self.needs_ctk:
            holders = [s for s in body if "ctk" in _bound(s)]
            if not holders:
                lines.append("import customtkinter as ctk")
            elif not any(isinstance(h, ast.Import) and any(a.name == "customtkinter" and a.asname == "ctk" for a in h.names)
                         for h in holders):
                self.refuse(holders[0], "'ctk' means something else in your code")
        if any(n.type == "FileUpload" for n in new) and not any(getattr(s, "name", "") == "_FileUpload" for s in body):
            component = _component_source(self.model).rstrip("\n").split("\n")
            lines += ["", ""] + component + [""]
        if lines:
            after = next((s for s in body if any(isinstance(n, _IMPORTS) and "customtkinter" in ast.unparse(n)
                                                 for n in ast.walk(s))), None)
            if after is None:
                self.refuse(body[0], "your code does not import customtkinter at the top")
            self.insert_after(after, lines)
        return bool(lines)
