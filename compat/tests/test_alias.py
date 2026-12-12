"""The old name serves the same modules as the new one. Run against an installed ictdesign:

    uv build --out-dir dist
    uv run --isolated --no-project --with dist/ictdesign-0.5.0-py3-none-any.whl \
        --with ./compat --with pytest pytest compat/tests
"""

import pickle
import subprocess
import sys
import warnings

import pytest


def test_importing_the_old_name_warns():
    sys.modules.pop("ictdesigntools", None)
    with pytest.warns(FutureWarning, match="ictdesigntools is now ictdesign"):
        import ictdesigntools  # noqa: F401 (imported for its warning)


def test_old_imports_are_the_new_modules():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", FutureWarning)
        import ictdesigntools
        import ictdesigntools.spaces.racks as old
        from ictdesigntools.serialize import to_dict

    import ictdesign
    import ictdesign.serialize
    import ictdesign.spaces.racks as new

    assert old is new
    assert to_dict is ictdesign.serialize.to_dict
    assert ictdesigntools.ICTDesignError is ictdesign.ICTDesignError
    assert ictdesigntools.__version__ == ictdesign.__version__


def test_objects_pickle_under_the_new_name():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", FutureWarning)
        from ictdesigntools.errors import ICTDesignError
    error = pickle.loads(pickle.dumps(ICTDesignError("x")))
    assert type(error).__module__ == "ictdesign.errors"


def test_the_old_module_runs_the_cli():
    args = ["grid", "cwdm", "--json"]
    old = [sys.executable, "-W", "ignore::FutureWarning", "-m", "ictdesigntools", *args]
    new = [sys.executable, "-m", "ictdesign", *args]
    run = {"capture_output": True, "text": True, "check": True}
    assert subprocess.run(old, **run).stdout == subprocess.run(new, **run).stdout
