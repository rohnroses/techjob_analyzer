import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def clear_settings_cache():
    modules_to_reset = [
        "app.core.config",
        "app.security",
    ]
    for module_name in modules_to_reset:
        if module_name in sys.modules:
            del sys.modules[module_name]
    yield
