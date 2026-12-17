# -*- coding: utf-8 -*-
"""Owner mode flag: only the fast raw feed is active.

Legacy path = profile templates, MLL scoring, stage-2 details, topic creation
and scored-card publication. Kept as a single switch so it cannot drift across
startup hooks.
"""

ENABLED = True


def legacy_enabled() -> bool:
    return not ENABLED
