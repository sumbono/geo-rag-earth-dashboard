"""Pipeline error types."""


class NoScenesError(RuntimeError):
    """A (tile, year) requested by config has zero usable scenes.

    Raised instead of emitting NaN/fabricated rows — the no-fake-numbers
    rule (spec anti-goal) makes a loud failure the only acceptable outcome.
    """


class CheckpointError(RuntimeError):
    """Checkpoint/state inconsistency (e.g. a zero-count region surviving finalize)."""
