"""Small constructors shared by CLI groups, terminal help and the README."""

import json

from .help import EXAMPLES


def group(parent, name, description):
    node = parent.add_parser(
        name,
        prog=parent._prog_prefix + " " + name,
        syntax="COMMAND",
        description=description,
        help=description,
    )
    return node.add_subparsers(title="Commands", required=True, metavar="COMMAND")


def leaf(parent, name, summary, example, handler, positionals=(), options=()):
    prog = parent._prog_prefix + " " + name
    syntax = []
    node = parent.add_parser(name, prog=prog, syntax="", description=summary, help=summary)
    for key, label, description in positionals:
        syntax.append(label)
        opts = (
            {"nargs": "?"}
            if label.startswith("[")
            else {"nargs": "+"}
            if label.endswith("...")
            else {}
        )
        node.add_argument(key, help=description, metavar=label.strip("[]"), **opts)
    for item in (*options, ("--json", "Print stable JSON instead of the terminal summary.")):
        flag, detail, *other = item
        opt = other[0] if other else {}
        bits = flag.split()
        if len(bits) > 1:
            opt = dict(opt, metavar=bits[1])
        else:
            opt = dict(opt, action="store_true")
        node.options.add_argument(bits[0], help=detail, **opt)
        syntax.append(flag if opt.get("required") else "[" + flag + "]")
    node.syntax = " ".join(syntax)
    node.set_defaults(handler=handler, operation=prog.removeprefix("cineyml "))
    EXAMPLES[prog.removeprefix("cineyml ")] = example
    return node


def emit(args, data):
    print(
        json.dumps(
            data, ensure_ascii=False, indent=None if args.json else 2, default=str, allow_nan=False
        )
    )
    return 0
