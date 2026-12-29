"""Keep cyclic collection outside timed mask evaluations."""
import gc
from contextlib import contextmanager


@contextmanager
def timed_batch():
    # After streaming millions of CSV records a cyclic collection inside a
    # regex call can exhaust its 10 ms budget. Keep that budget unchanged.
    enabled = gc.isenabled()
    gc.collect()
    gc.disable()
    try:
        yield
    finally:
        if enabled:
            gc.enable()
