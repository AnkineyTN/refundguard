"""Beat catalog and challenge builder (task A2; docs/contracts/ai.md section 4).

``load_catalog()`` reads ``catalog.json``; ``build_challenge(...)`` turns the items of groups (a) and (b) into the
full challenge (3 to 15 beats) with every random part drawn on the server.
"""

from app.challenge.builder import (
    DEFAULT_HIGH_VALUE_ORDER_VND,
    HIGH_VALUE_ENV,
    TIME_LIMIT_S,
    ChallengeItem,
    beat_count,
    build_beat,
    build_challenge,
    default_rng,
    high_value_threshold_vnd,
    split_groups,
)
from app.challenge.catalog import (
    EXTRA_SAME_OBJECT_TEMPLATE_ID,
    SIZE_LABEL_TEMPLATE_ID,
    WHOLE_ITEM_COLOR_TEMPLATE_ID,
    WHOLE_ITEM_TEMPLATE_ID,
    WHOLE_ITEM_TEMPLATE_IDS,
    extra_template,
    load_catalog,
    validate_catalog,
)
from app.challenge.errors import CatalogError, ChallengeError
from app.challenge.wording import MAX_LOCATION_CHARS, render_instruction

__all__ = [
    "DEFAULT_HIGH_VALUE_ORDER_VND",
    "EXTRA_SAME_OBJECT_TEMPLATE_ID",
    "HIGH_VALUE_ENV",
    "MAX_LOCATION_CHARS",
    "SIZE_LABEL_TEMPLATE_ID",
    "TIME_LIMIT_S",
    "WHOLE_ITEM_COLOR_TEMPLATE_ID",
    "WHOLE_ITEM_TEMPLATE_ID",
    "WHOLE_ITEM_TEMPLATE_IDS",
    "CatalogError",
    "ChallengeError",
    "ChallengeItem",
    "beat_count",
    "build_beat",
    "build_challenge",
    "default_rng",
    "extra_template",
    "high_value_threshold_vnd",
    "load_catalog",
    "render_instruction",
    "split_groups",
    "validate_catalog",
]
