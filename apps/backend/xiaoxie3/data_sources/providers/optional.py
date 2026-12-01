from __future__ import annotations


class OptionalPythonProvider:
    def dependency_status(self, modules: tuple[str, ...]) -> tuple[list[str], list[str]]:
        available: list[str] = []
        missing: list[str] = []
        for module in modules:
            try:
                __import__(module)
                available.append(module)
            except Exception:
                missing.append(module)
        return available, missing

