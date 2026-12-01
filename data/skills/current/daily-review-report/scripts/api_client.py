from __future__ import annotations

import sys
import importlib.util
from pathlib import Path


SHARED_API_CLIENT = Path(__file__).resolve().parents[2] / "_shared" / "scripts" / "api_client.py"
spec = importlib.util.spec_from_file_location("_reviewstock_shared_api_client", SHARED_API_CLIENT)
if spec is None or spec.loader is None:
    raise ImportError(f"Cannot load shared api_client at {SHARED_API_CLIENT}")

module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)

ApiTokenPool = module.ApiTokenPool
http_json = module.http_json
is_token_error = module.is_token_error
safe_url = module.safe_url
