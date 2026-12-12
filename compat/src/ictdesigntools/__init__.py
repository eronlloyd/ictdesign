"""ictdesigntools is now ictdesign: this package only forwards imports to it."""

import importlib
import importlib.abc
import importlib.util
import sys
import warnings

warnings.warn(
    "ictdesigntools is now ictdesign: 'pip install ictdesign' and change "
    "'ictdesigntools' to 'ictdesign' in imports. The old name keeps working until ictdesign 1.0.",
    FutureWarning,
    stacklevel=2,
)

_OLD, _NEW = "ictdesigntools", "ictdesign"


class _Alias(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Serves ictdesigntools.x as the same module object as ictdesign.x."""

    def find_spec(self, fullname, path, target=None):
        if fullname.startswith(_OLD + ".") and fullname != _OLD + ".__main__":
            return importlib.util.spec_from_loader(fullname, self)
        return None

    def create_module(self, spec):
        return importlib.import_module(_NEW + spec.name[len(_OLD) :])

    def exec_module(self, module):
        pass  # already executed under its new name


sys.meta_path.insert(0, _Alias())

_new = importlib.import_module(_NEW)
globals().update({k: v for k, v in vars(_new).items() if not k.startswith("__")})
__version__ = _new.__version__
__all__ = getattr(_new, "__all__", [])
