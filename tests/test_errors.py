import importlib
import inspect
import pkgutil

import pytest

import ictdesign
from ictdesign import ICTDesignError
from ictdesign.errors import ICTDesignError as Base

# The command line's own error, which it turns into exit code 2; not part of the library's API.
NOT_LIBRARY = {"ictdesign.cli.InputError", "ictdesign.ifc.model.LeftOutWarning"}  # a warning


def library_errors():
    found = {}
    for info in pkgutil.walk_packages(ictdesign.__path__, "ictdesign."):
        if info.name.endswith("__main__"):  # importing it runs the command line
            continue
        module = importlib.import_module(info.name)
        for name, obj in vars(module).items():
            if (inspect.isclass(obj) and issubclass(obj, BaseException)
                    and obj.__module__ == info.name):  # fmt: skip
                found[f"{info.name}.{name}"] = obj
    return found


def test_the_base_is_a_value_error_exported_at_the_top():
    assert ICTDesignError is Base and issubclass(ICTDesignError, ValueError)


def test_every_library_error_shares_the_base():
    errors = library_errors()
    assert len(errors) >= 31
    outside = sorted(n for n, cls in errors.items()
                     if not issubclass(cls, ICTDesignError) and n not in NOT_LIBRARY)  # fmt: skip
    assert outside == []


def test_one_module_or_all_of_them():
    from ictdesign.copper.interfaces import InterfaceError as CopperInterfaceError
    from ictdesign.optical.interfaces import InterfaceError, interface

    with pytest.raises(ICTDesignError) as caught:
        interface("no-such-interface")
    assert isinstance(caught.value, InterfaceError)
    assert not isinstance(caught.value, CopperInterfaceError)


def test_no_bare_value_error_is_raised():
    """Every rejected value raises the module's own error or ``ICTDesignError`` (#284)."""
    import ast
    from pathlib import Path

    src = Path(ictdesign.__file__).parent
    bare = []
    for path in sorted(src.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Raise) and node.exc is not None:
                exc = node.exc.func if isinstance(node.exc, ast.Call) else node.exc
                if isinstance(exc, ast.Name) and exc.id == "ValueError":
                    bare.append(f"{path.relative_to(src)}:{node.lineno}")
    assert bare == []


def test_a_module_error_is_caught_as_its_own_and_as_the_base():
    from ictdesign.cabling.connectors import ConnectorError, connector
    from ictdesign.spaces.racks import RackError, rack_type

    with pytest.raises(ConnectorError, match="Unknown connector"):
        connector("no-such-plug")
    with pytest.raises(RackError):
        rack_type("no-such-rack")
    assert issubclass(RackError, ICTDesignError) and issubclass(RackError, ValueError)
