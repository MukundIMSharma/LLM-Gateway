"""In-memory virtual-key store.

No FastAPI, no provider logic, no persistence. Re-seeded every boot
(see PLAN.md section 3: "Persistence — None"). The only stored counter
that changes is `requests_used`; `spend`/`remaining` are derived at read
time so one number can't drift out of sync with itself.
"""

from dataclasses import dataclass


@dataclass
class VirtualKey:
    key: str
    budget: int  # unit: requests (PLAN.md section 3, "Budget unit")
    requests_used: int = 0
    tokens_in: int = 0
    tokens_out: int = 0

    def has_budget(self) -> bool:
        """True while the key has at least one request left in its budget."""
        return self.requests_used < self.budget

    def remaining(self) -> int:
        """Requests left. Clamped at 0 so it never reports negative."""
        return max(0, self.budget - self.requests_used)


# Seeded on boot, no setup step (PLAN.md section 2).
KEYS: dict[str, VirtualKey] = {
    "vk_open": VirtualKey(key="vk_open", budget=50),
    "vk_tiny": VirtualKey(key="vk_tiny", budget=3),
    "vk_edge": VirtualKey(key="vk_edge", budget=1),
}
