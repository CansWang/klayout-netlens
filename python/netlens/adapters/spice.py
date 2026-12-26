"""Structural SPICE subset. Never execute controls or resolve external includes."""
import re

from ..model import Circuit


def positional(args):
    """Stop before parameter declarations, including a spaced assignment."""
    for i, value in enumerate(args):
        if value.upper() == "PARAMS:" or "=" in value:
            if value.startswith("="):
                if not i:
                    raise ValueError("Missing parameter name")
                i -= 1
            return args[:i]
    return args


def load(path, top=None, models=None, *, first_line_title=False):
    models = {k.upper(): v.upper() for k, v in (models or {}).items()}
    lines = []
    if type(first_line_title) is not bool:
        raise ValueError("circuit.first_line_title must be a boolean")
    for number, raw in enumerate(path.read_text().splitlines()):
        if number == 0 and first_line_title:
            continue
        line = raw.split("$")[0].split(";")[0].strip()
        if not line or line.startswith("*"):
            continue
        if line.startswith("+"):
            if not lines:
                raise ValueError("Orphan continuation")
            lines[-1] += " " + line[1:]
        else:
            lines.append(line)
    cells = {"": ([], [])}
    scope = ""
    for index, line in enumerate(lines):
        tag, *args = line.split()
        op = tag.upper()
        if op == ".SUBCKT":
            if scope or not args or args[0].upper() in cells:
                raise ValueError(f"Invalid or duplicate subcircuit {line}")
            args = positional(args)
            if not args:
                raise ValueError("Missing subcircuit name")
            scope = args[0].upper()
            if len({n.casefold() for n in args[1:]}) != len(args)-1:
                raise ValueError(f"Duplicate port in {scope}")
            cells[scope] = (args[1:], [])
        elif op == ".ENDS":
            if not scope or (args and args[0].upper() != scope):
                raise ValueError("Mismatched .ends")
            scope = ""
        elif op in (".TITLE", ".PARAM", ".MODEL"):
            continue
        elif op == ".END":
            break
        elif op[0] in "MRCX":
            if (index == 0 and op[0] in "RC" and len(args) >= 3
                    and re.fullmatch(r"[A-Za-z_]+", args[2])):
                raise ValueError("Ambiguous first line. Mark titles with * or set "
                                 "circuit.first_line_title=true. Use braces for symbolic values.")
            cells[scope][1].append((tag, args))
        else:
            raise ValueError(f"Unsupported SPICE statement {tag}")
    if scope:
        raise ValueError("Unclosed subcircuit")
    root = top.upper() if top else ""
    if root not in cells:
        raise ValueError(f"Unknown subcircuit {root}")
    circuit = Circuit(set(cells[root][0]))

    def expand(cell, path, ports, stack):
        if cell in stack:
            raise ValueError("Recursive subcircuit")
        # SPICE node identity is local to this instance. Preserve the spelling
        # of the formal port or the first reference for display and labels.
        nodes_by_name = {formal.casefold(): actual for formal, actual in ports.items()}

        def net(n):
            return nodes_by_name.setdefault(n.casefold(), n if not path or n == "0" else path + "/" + n)

        for tag, args in cells[cell][1]:
            op = tag[0].upper()
            if op == "X":
                nodes = positional(args)
                if not nodes or nodes[-1].upper() not in cells:
                    raise ValueError(f"Unknown subcircuit on {tag}")
                child = nodes[-1].upper()
                formals = cells[child][0]
                if len(nodes)-1 != len(formals):
                    raise ValueError(f"Port count mismatch on {tag}")
                expand(child, (path + "/" + tag).strip("/"),
                       dict(zip(formals, map(net, nodes[:-1]))), stack + [cell])
            else:
                names = "DGSB" if op == "M" else "+-"
                if len(args) < len(names)+1:
                    raise ValueError(f"Missing terminals or value on {tag}")
                kind = args[4].upper() if op == "M" else op
                circuit.add((path, tag), models.get(kind, kind) if op == "M" else kind,
                            dict(zip(names, map(net, args))))
    expand(root, "", {name: name for name in circuit.ports}, [])
    return circuit
