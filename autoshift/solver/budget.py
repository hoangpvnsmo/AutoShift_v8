"""Wall-clock budgets include model construction. Stage limits remain upper bounds."""

from dataclasses import dataclass, field
from time import monotonic


@dataclass(frozen=True)
class TimeBudget:
    seconds: float
    started: float = field(default_factory=monotonic)

    def remaining(self):
        return max(0.0, self.seconds - (monotonic() - self.started))

    def reserve(self, seconds):
        return max(0.0, self.remaining() - seconds)

    def optional(self, requested):
        # Hints may use at most a third of the remaining budget.
        return min(requested, self.remaining() / 3)

    def stage(self, limit, pending):
        # Distribute unused time among unresolved goals, favouring earlier ranks.
        left = self.remaining()
        share = 2 * left / (max(1, pending) + 1)
        return min(left, limit or left, share)
