"""Statistics: pure functions of the learner cache (plan v2 section 4.4, S02 2.6).

Nothing here writes. The event files stay the source of truth; the SQLite cache is a
disposable copy, so every value can be rebuilt by wiping the cache and reading it again.
"""

from sunreeview.stats.learner import learner_stats, local_today

__all__ = ["learner_stats", "local_today"]
