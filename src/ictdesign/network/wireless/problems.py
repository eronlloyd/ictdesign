"""The problems wireless checks report: the library's one ``Problem`` shape
(``ictdesign.problems``), a ``kind``, a ``message`` that says what is wrong and what would fix
it, ``refs`` to what was checked (part slugs, node names), and a ``severity``.

>>> p = Problem("power", "The 2-way splitter takes 300 W; 400 W is fed to it.", ("das-splitter-2",))
>>> p.is_error, p.refs
(True, ('das-splitter-2',))
"""

from ...problems import Problem, errors, warnings

__all__ = ["Problem", "errors", "warnings"]
