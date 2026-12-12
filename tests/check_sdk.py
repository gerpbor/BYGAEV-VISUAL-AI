"""Static check against the official stable stubs.zip, without importing SDK code."""
import ast
import hashlib
import io
import sys
import zipfile
from pathlib import Path

raw = Path(sys.argv[1]).read_bytes()
assert hashlib.sha256(raw).hexdigest() == "6fb682a6ad926bc5a292cec912eefbc30f8a0bde2fb6770004bc86fa2aa976ac"
inner = zipfile.ZipFile(io.BytesIO(zipfile.ZipFile(io.BytesIO(raw)).read("pyi-files.zip")))
modules = {n[:-4].replace("/", "."): ast.parse(inner.read(n)) for n in inner.namelist() if n.endswith(".pyi")}
plugin = ast.parse((Path(__file__).resolve().parents[1] / "bygaev_visual_ai.plugin").read_text())
functions = {}
classes = {}
for item in plugin.body:
    if isinstance(item, ast.ImportFrom):
        for alias in item.names:
            node = next(x for x in modules[item.module].body if getattr(x, "name", None) == alias.name)
            if isinstance(node, ast.ClassDef):
                classes[node.name] = node
            else:
                functions[node.name] = node.args.args
for name, cls in classes.items():
    if name == "MenuItemType":
        assert any(isinstance(n, ast.Assign) and n.targets[0].id == "CHAT_ACTION_MENU" for n in cls.body)
    elif name in ("BasePlugin", "AlertDialogBuilder"):
        for n in cls.body:
            if isinstance(n, ast.FunctionDef):
                functions[name if n.name == "__init__" else n.name] = n.args.args[1:] + n.args.kwonlyargs
    else:
        functions[name] = [ast.arg(arg=n.target.id) for n in cls.body if isinstance(n, ast.AnnAssign)]
used = set()
for n in ast.walk(plugin):
    if not isinstance(n, ast.Call):
        continue
    name = getattr(n.func, "id", getattr(n.func, "attr", None))
    if name not in functions:
        continue
    params = [x.arg for x in functions[name]]
    assert len(n.args) <= len(params), name
    assert all(k.arg in params[len(n.args):] for k in n.keywords), name
    used.add(name)
expected = set("""get_setting set_setting import_settings add_menu_item remove_menu_item
copy_to_clipboard run_on_ui_thread get_last_fragment AlertDialogBuilder set_title set_message
set_positive_button set_negative_button set_neutral_button set_on_dismiss_listener set_items
set_view show dismiss MenuItemData Header Text Divider Selector Switch Input""".split())
assert expected <= used, expected-used
print("SDK 1.4.6.4 stable —", len(used), "call names checked:", ", ".join(sorted(used)))
