"""Pipeline error types."""


class NoScenesError(RuntimeError):
    """A configured YEAR has zero usable scenes across the entire manifest.

    Raised year-globally as ``NoScenesError(year, "*")`` by select — a year
    with no scenes anywhere would fabricate the time series, so the
    no-fake-numbers rule (spec anti-goal) makes a loud failure the only
    acceptable outcome. Per-tile gaps are NOT errors: they are the normal
    spatial mosaic the display buffers fill in.
    """


class CheckpointError(RuntimeError):
    """Checkpoint/state inconsistency (e.g. a zero-count region surviving finalize)."""
