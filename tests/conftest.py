"""Load api.py and const.py as standalone modules, bypassing the
custom_components.lkos_kita package __init__ (which imports Home Assistant
core modules that are not installed in this lightweight test environment).
"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPONENT_DIR = ROOT / "custom_components" / "lkos_kita"


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, COMPONENT_DIR / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_const = _load("lkos_kita_const", "const.py")
sys.modules["lkos_kita_const"] = _const
# api.py does `from .const import ...` (relative import) - make that resolve
# by registering it under the exact dotted path api.py expects when loaded
# as part of a package, using a minimal fake package.
import types  # noqa: E402

pkg = types.ModuleType("custom_components")
pkg.__path__ = [str(ROOT / "custom_components")]
sys.modules.setdefault("custom_components", pkg)

sub_pkg = types.ModuleType("custom_components.lkos_kita")
sub_pkg.__path__ = [str(COMPONENT_DIR)]
sys.modules["custom_components.lkos_kita"] = sub_pkg

sys.modules["custom_components.lkos_kita.const"] = _const

_api = _load("custom_components.lkos_kita.api", "api.py")
