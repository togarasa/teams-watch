"""Static checks of blue_alert.ps1 (the alert itself is checked visually by docs/tools/capture_screens.py)."""
import pathlib
import re

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "blue_alert.ps1"
AUTOMATIC = {"true", "false", "null", "args", "_", "pid", "psscriptroot", "lastexitcode"}


def variables(source):
    code = "\n".join(re.sub(r"\s#\s.*$|^\s*#.*$", "", line) for line in source.splitlines())   # drop comments
    return set(re.findall(r"\$(?:script:)?([A-Za-z_][A-Za-z0-9_]*)", code))


def test_no_variables_that_differ_only_in_case():
    """PowerShell names are case-insensitive: $Head and $head are ONE variable. That once made the
    headline show 'System.Windows.Forms.Label, Text:'."""
    names = variables(SCRIPT.read_text(encoding="utf-8-sig")) - {n for n in AUTOMATIC}
    by_lower = {}
    for name in names:
        by_lower.setdefault(name.lower(), set()).add(name)
    clashes = {k: v for k, v in by_lower.items() if len(v) > 1 and k not in AUTOMATIC}
    assert clashes == {}


def test_parameters_used_by_the_watcher_exist():
    source = SCRIPT.read_text(encoding="utf-8-sig")
    for param in ("MessageB64", "HeadB64", "ColorHex", "DarkenEveryMin", "NoBeep", "AutoOkAfterMs", "Label"):
        assert re.search(rf"\${param}\b", source), param


def test_clash_detector_finds_a_clash():
    assert variables("$a = 1  # not $B") == {"a"}
    names = variables("$Head = 1; $head = 2")
    assert {n.lower() for n in names} == {"head"} and len(names) == 2


def test_label_variables_are_never_reassigned():
    """A variable holding a label (`$x = New-Label ...`) must not be assigned anything else, in any
    spelling: that is how the headline text once got replaced by the label."""
    source = SCRIPT.read_text(encoding="utf-8-sig")
    code = "\n".join(re.sub(r"\s#\s.*$|^\s*#.*$", "", line) for line in source.splitlines())
    labels = {m.lower() for m in re.findall(r"\$(\w+)\s*=\s*New-Label", code)}
    assert labels, "expected label variables"
    for name in labels:
        assignments = re.findall(rf"\${name}\s*=(?!=)\s*(.+)", code, flags=re.I)
        assert all(a.strip().startswith("New-Label") for a in assignments), (name, assignments)


def test_reassignment_detector_catches_same_case_reuse():
    code = "$head = 'NEW TEAMS MESSAGE'\n$head = New-Label 'Top'"
    labels = {m.lower() for m in re.findall(r"\$(\w+)\s*=\s*New-Label", code)}
    bad = [a for n in labels for a in re.findall(rf"\${n}\s*=(?!=)\s*(.+)", code, flags=re.I)
           if not a.strip().startswith("New-Label")]
    assert bad == ["'NEW TEAMS MESSAGE'"]
