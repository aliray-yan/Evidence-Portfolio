# Third-party notices — development inventory

This private development slice uses the packages below. Preserve the upstream license text from each installed distribution before public release; this inventory is not a replacement for those licenses. Original source release licensing remains pending.

| Component | Version used | Upstream | License |
|---|---|---|---|
| Godot Engine/editor/export runtime | 4.6.3 | https://github.com/godotengine/godot | MIT; includes additional engine dependency notices |
| FastAPI | 0.115.0 | https://github.com/fastapi/fastapi | MIT |
| Pydantic | 2.9.2 | https://github.com/pydantic/pydantic | MIT |
| Uvicorn | 0.30.6 | https://github.com/encode/uvicorn | BSD-3-Clause |
| websockets | 16.0 | https://github.com/python-websockets/websockets | BSD-3-Clause |
| React/React DOM | 19.2.0 | https://github.com/facebook/react | MIT |
| Recharts | 3.2.1 | https://github.com/recharts/recharts | MIT |
| Vite | 7.1.7 | https://github.com/vitejs/vite | MIT |
| TypeScript | 5.9.3 | https://github.com/microsoft/TypeScript | Apache-2.0 |
| pytest | 8.3.3 | https://github.com/pytest-dev/pytest | MIT |
| HTTPX | 0.28.1 | https://github.com/encode/httpx | BSD-3-Clause |

The npm lockfile captures frontend transitive versions. Python transitive dependencies currently use the installed compatible environment, not a fully locked reproducible release image. A complete transitive license bundle and dependency lock review remain Phase 6 release work. Python and SQLite also have their own runtime notices.
