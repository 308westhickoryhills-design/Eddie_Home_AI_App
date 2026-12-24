"""Optional text providers. Never activated by household configuration."""

from collections.abc import AsyncIterator, Callable
from typing import Protocol


class PrivateProvider(Protocol):
    def stream(self, *, prompt: str, account: str) -> AsyncIterator[str]: ...


class Strata:
    """Inject a trusted, documented deployment transport. No endpoint guessing."""

    def __init__(self, transport: Callable[[str], AsyncIterator[str]]):
        self.transport = transport

    async def stream(self, *, prompt: str, account: str):
        if not account or not prompt.strip():
            raise ValueError("Account and prompt required")
        async for part in self.transport(prompt):
            if not isinstance(part, str):
                raise TypeError("Invalid Strata reply")
            yield part


class AccountProviders:
    def __init__(self):
        self.bindings: dict[str, PrivateProvider] = {}

    def select(self, authenticated_account: str) -> PrivateProvider:
        if authenticated_account not in self.bindings:
            raise PermissionError("Provider not connected")
        return self.bindings[authenticated_account]
