"""``ictutils ui``: the ``ictutils`` commands as a web page on your own computer, for people who
would rather fill in a form than type a command.

It needs nothing but Python and a browser. The page answers only on this computer
(``127.0.0.1``), sends nothing anywhere else, and keeps nothing: picked files are copied to a
temporary folder, and deleted once the command has run.

* :mod:`ictdesign.ui.forms`: the commands offered, and their options as forms;
* :mod:`ictdesign.ui.jobs`: a run of one command, with its files;
* :mod:`ictdesign.ui.server`: the server and its checks.
"""

from .forms import OFFERED, Form, FormError, all_forms, arguments, form
from .server import LocalPage

__all__ = ["OFFERED", "Form", "FormError", "LocalPage", "all_forms", "arguments", "form"]
