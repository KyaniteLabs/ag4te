"""Let pytest collect this folder where Hermes is not installed.

pytest imports ``plugins/ag4te-hermes/__init__.py`` to collect the package's tests. That module is
the plugin's ``hermes_sdk`` declaration, and the SDK ships only inside Hermes Agent (>= 1.1.0).
Without Hermes (the plain repo venv, the OS legs of the test matrix) this stand-in takes the
SDK's place so that import succeeds and nothing more: the Hermes-free tests load ``core.py``
themselves, and the SDK tests skip on ``hermes_sdk.testing``, which the stand-in does not have.
"""

import importlib.util
import sys
import types

if importlib.util.find_spec("hermes_sdk") is None:

    class _Declarations:
        """Accepts the decorators __init__.py applies, and records nothing."""

        def setup(self, fn):
            return fn

        def command(self, *_args, **_kwargs):
            return lambda fn: fn

        def tool(self, *_args, **_kwargs):
            return lambda fn: fn

        def skill(self, *_args, **_kwargs):
            return None

    _sdk = types.ModuleType("hermes_sdk")
    _sdk.__doc__ = "pytest collection stand-in; the real SDK ships with Hermes Agent >= 1.1.0"
    _sdk.Plugin = _Declarations
    _sdk.CommandContext = _sdk.SetupContext = _sdk.ToolCall = object
    sys.modules["hermes_sdk"] = _sdk
