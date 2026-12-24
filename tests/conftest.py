import os
import sys
import types
from pathlib import Path

# make the app modules importable and keep tests offline
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.pop("GROQ_API_KEY", None)

# CI installs groq and python-dotenv; these stand-ins only cover a bare local run
try:
    import dotenv  # noqa: F401
except ImportError:
    sys.modules["dotenv"] = types.SimpleNamespace(load_dotenv=lambda *a, **k: None)
try:
    import groq  # noqa: F401
except ImportError:
    def _no_client(**_):
        raise RuntimeError("no groq in this environment")
    sys.modules["groq"] = types.SimpleNamespace(Groq=_no_client)
