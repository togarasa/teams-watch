"""Architecture tests: the layer rules of docs/architecture.md, checked on the source code."""
import ast
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PKG = ROOT / "teamswatch"

DOMAIN_STDLIB = {"re", "html", "urllib.parse", "datetime", "dataclasses", "typing", "__future__", "math", "enum"}
APPLICATION_STDLIB = {"typing", "dataclasses", "datetime", "__future__", "enum"}
UI_STDLIB = {"tkinter", "typing", "dataclasses", "__future__", "enum", "time"}
DYNAMIC = {"__import__", "importlib", "eval", "exec", "compile", "globals", "vars", "getattr", "setattr"}
IO_NAMES = {"open", "print", "input", "breakpoint", "__builtins__", "__loader__", "__spec__"}
# attribute hops that reach other modules or builtins (e.g. dataclasses.sys.modules['os'])
ESCAPE_ATTRS = {"sys", "modules", "__builtins__", "__dict__", "__globals__", "__subclasses__", "__import__",
                "import_module", "__loader__", "__code__", "f_globals", "f_builtins"}


def bound_names(tree):
    """Names the module defines itself (assignments, parameters, functions, classes, imports)."""
    bound = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del))}
    bound |= {a.arg for n in ast.walk(tree) if isinstance(n, ast.arguments)
              for a in n.posonlyargs + n.args + n.kwonlyargs + [n.vararg, n.kwarg] if a}
    bound |= {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    return bound


def forbidden_names(path, names):
    """Builtins from `names` that are referenced anywhere (called, aliased, passed) and not defined
    locally, plus attribute hops that escape to other modules or builtins."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    loaded = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    escapes = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr in ESCAPE_ATTRS}
    return ((loaded - bound_names(tree)) & names) | escapes


def infrastructure_strings(path):
    """String literals naming the infrastructure package (dynamic-import bait)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and "teamswatch.infrastructure" in n.value]


def check_inner_layer(path, allowed_pkgs, allowed_stdlib):
    """Shared rule for domain, application and ui: allow-listed imports, no dynamic imports, no direct I/O."""
    for name in imports_of(path):
        if name.startswith("teamswatch"):
            assert _matches(name, allowed_pkgs), f"{path.name} imports {name}"
        else:
            assert _stdlib_root(name) in allowed_stdlib, f"{path.name} imports {name}"
    assert not forbidden_names(path, DYNAMIC | IO_NAMES), f"{path.name} uses {forbidden_names(path, DYNAMIC | IO_NAMES)}"
    assert not infrastructure_strings(path), f"{path.name} names infrastructure in a string"


def modules():
    return sorted(p for p in PKG.rglob("*.py"))


def layer_of(path):
    rel = path.relative_to(PKG).parts
    return rel[0] if len(rel) > 1 else path.stem  # "domain", "application", ... or "bootstrap"/"__init__"


def imports_of(path):
    """Absolute module names imported by a file (relative imports resolved)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    pkg_parts = ["teamswatch"] + list(path.relative_to(PKG).parts[:-1])
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = pkg_parts[: len(pkg_parts) - node.level + 1]
                mod = ".".join(base + ([node.module] if node.module else []))
            else:
                mod = node.module
            names.add(mod)
            # `from teamswatch.application import ports` -> also the submodule
            names.update(f"{mod}.{a.name}" for a in node.names if mod and mod.startswith("teamswatch"))
    return names


def _matches(name, prefixes):
    return any(name == p or name.startswith(p + ".") for p in prefixes)


def _stdlib_root(name):
    return name if name in ("urllib.parse", "urllib.request") else name.split(".")[0]


@pytest.mark.parametrize("path", modules(), ids=lambda p: str(p.relative_to(ROOT)))
def test_every_module_belongs_to_a_layer(path):
    assert layer_of(path) in {"domain", "application", "infrastructure", "ui", "bootstrap", "__init__"}


@pytest.mark.parametrize("path", [p for p in modules() if layer_of(p) == "domain"], ids=lambda p: p.name)
def test_domain_is_pure(path):
    check_inner_layer(path, ["teamswatch.domain"], DOMAIN_STDLIB)


@pytest.mark.parametrize("path", [p for p in modules() if layer_of(p) == "application"], ids=lambda p: p.name)
def test_application_depends_only_on_domain_and_ports(path):
    check_inner_layer(path, ["teamswatch.domain", "teamswatch.application"], APPLICATION_STDLIB)


@pytest.mark.parametrize("path", [p for p in modules() if layer_of(p) == "infrastructure"], ids=lambda p: p.name)
def test_infrastructure_does_not_reach_outwards(path):
    for name in imports_of(path):
        if name.startswith("teamswatch"):
            assert _matches(name, ["teamswatch.domain", "teamswatch.application.ports",
                                   "teamswatch.infrastructure"]), f"{path.name} imports {name}"


@pytest.mark.parametrize("path", [p for p in modules() if layer_of(p) == "ui"], ids=lambda p: p.name)
def test_ui_uses_application_only(path):
    check_inner_layer(path, ["teamswatch.domain", "teamswatch.application", "teamswatch.ui"], UI_STDLIB)


@pytest.mark.parametrize("script", ["teams_watch.py", "teams_watch_gui.pyw"])
def test_entry_scripts_only_call_bootstrap(script):
    names = imports_of_any(ROOT / script)
    assert {n for n in names if n.startswith("teamswatch")} <= {"teamswatch.bootstrap",
                                                                 "teamswatch.bootstrap.run_watcher",
                                                                 "teamswatch.bootstrap.run_gui"}
    assert len((ROOT / script).read_text(encoding="utf-8").splitlines()) < 25, "entry script must stay thin"


def imports_of_any(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            out.add(node.module)
            out.update(f"{node.module}.{a.name}" for a in node.names)
    return out


def test_only_bootstrap_wires_infrastructure():
    users = [p.name for p in modules()
             if layer_of(p) not in ("infrastructure", "bootstrap")
             and (any(n.startswith("teamswatch.infrastructure") for n in imports_of(p)) or infrastructure_strings(p))]
    assert users == []


# ------------------------------------------------------------------ the checker itself 
BYPASSES = {
    "domain": ["def f():\n    return __import__('os').listdir('.')\n",
               "import dataclasses\ndef f():\n    return dataclasses.sys.modules['os']\n",
               "def f():\n    return __builtins__['open']('x')\n",
               "def f(x):\n    return x.__globals__\n",
               "o = open\ndef f():\n    return o('config.json').read()\n",
               "import builtins as b\n"],
    "application": ["def f():\n    print('x')\n    return open('config.json').read()\n",
                    "def f():\n    return __import__('teamswatch.infrastructure.processes')\n",
                    "import importlib\n",
                    "def f(m):\n    return getattr(m, 'open')('x')\n",
                    "import typing\ndef f():\n    return typing.sys.modules['subprocess']\n",
                    "from ..domain import settings\ndef f():\n    return settings.re.sys.modules['os']\n"],
    "ui": ["import webbrowser\n", "import winreg\n", "import logging\n",
           "import importlib\ndef f():\n    return importlib.import_module('teamswatch.infrastructure.processes')\n",
           "def f():\n    return open('config.json')\n"],
}


@pytest.mark.parametrize("layer,code", [(l, c) for l, cs in BYPASSES.items() for c in cs])
def test_checker_catches_known_bypasses(tmp_path, layer, code):
    target = tmp_path / "teamswatch" / layer / "evil.py"
    target.parent.mkdir(parents=True)
    target.write_text(code, encoding="utf-8")
    allowed = {"domain": (["teamswatch.domain"], DOMAIN_STDLIB),
               "application": (["teamswatch.domain", "teamswatch.application"], APPLICATION_STDLIB),
               "ui": (["teamswatch.domain", "teamswatch.application", "teamswatch.ui"], UI_STDLIB)}[layer]
    global PKG
    old, PKG = PKG, tmp_path / "teamswatch"
    try:
        with pytest.raises(AssertionError):
            check_inner_layer(target, *allowed)
    finally:
        PKG = old


@pytest.mark.parametrize("path", modules(), ids=lambda p: str(p.relative_to(ROOT)))
def test_clean_code_limits(path):
    """Small modules and functions: no module over 300 lines, no function over 60 lines."""
    src = path.read_text(encoding="utf-8")
    assert len(src.splitlines()) <= 300, f"{path.name} is too long"
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            length = node.end_lineno - node.lineno + 1
            assert length <= 60, f"{path.name}:{node.name} has {length} lines"


@pytest.mark.parametrize("code", [
    "def f(vars):\n    return vars + 1\n",                 # a parameter named like a builtin
    "def f():\n    print = 3\n    return print\n",        # a local named like a builtin
    "class open:\n    pass\n",
    "def f(cfg):\n    return cfg.modules_count\n",          # attribute merely starting like 'modules'
])
def test_checker_has_no_false_positives_on_local_names(tmp_path, code):
    target = tmp_path / "teamswatch" / "domain" / "ok.py"
    target.parent.mkdir(parents=True)
    target.write_text(code, encoding="utf-8")
    global PKG
    old, PKG = PKG, tmp_path / "teamswatch"
    try:
        check_inner_layer(target, ["teamswatch.domain"], DOMAIN_STDLIB)
    finally:
        PKG = old


# ------------------------------------------------------------------ platforms
PLATFORM_MARKERS = {
    "windows.py": ["windll", "startfile", "winreg", "msvcrt", "taskkill", "pythonw", "WScript.Shell", "wpndatabase"],
    "macos.py": ["lsappinfo", "CoreGraphics", "com.microsoft.teams", "usernoted", "LaunchAgents", "launchctl"],
    "linux.py": ["dbus-monitor", "xdotool", "xrandr", "xdg-open", "freedesktop", ".config/autostart"],
}
PLATFORM_SWITCH = ["sys.platform", "platform.system", "os.name"]
MAY_SWITCH = {"bootstrap.py", "platforms.py"}


def _source_without_comments(path):
    """Code and string literals, without comments and docstrings (documentation may name any OS)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr) \
                and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
            body[0] = ast.Pass()
    return ast.unparse(tree)


@pytest.mark.parametrize("path", modules(), ids=lambda p: str(p.relative_to(ROOT)))
def test_os_specific_names_stay_in_their_platform_module(path):
    code = _source_without_comments(path)
    for owner, markers in PLATFORM_MARKERS.items():
        if path.name == owner:
            continue
        found = [m for m in markers if m in code]
        assert not found, f"{path.relative_to(ROOT)} uses {found}, which belong in infrastructure/{owner}"


@pytest.mark.parametrize("path", modules(), ids=lambda p: str(p.relative_to(ROOT)))
def test_only_the_composition_root_switches_on_the_os(path):
    if path.name in MAY_SWITCH:
        return
    code = _source_without_comments(path)
    assert not [s for s in PLATFORM_SWITCH if s in code], f"{path.name} decides by OS; only {MAY_SWITCH} may"


def test_every_platform_module_exists():
    for owner in PLATFORM_MARKERS:
        assert (PKG / "infrastructure" / owner).exists(), owner
