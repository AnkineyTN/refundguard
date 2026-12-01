"""Reply drafts as the seller sees them (C2g).

The stored `reply_drafts` of a verdict stay as the AI function wrote them. When they are read, the
`request_more_evidence` draft gets the link of the shop at its end, so the seller can paste it and send it at once
(api.md section 5, note on the conclusion page). The link holds the `shop_id` only (invariant 9).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.accounts import shop_url

_MORE_EVIDENCE = "request_more_evidence"


def drafts_for_seller(reply_drafts: Mapping[str, Any] | None, shop_id: str) -> dict[str, Any] | None:
    """Return a copy of `reply_drafts` whose `request_more_evidence` text ends with ` Link: {shop link}`.

    `refund` and `reject` are kept as they are. A text that already holds the link is kept, so the link is never added
    twice. A null `reply_drafts` (a group (c) item, or an item with no conclusion yet) gives null.
    """
    if reply_drafts is None:
        return None
    drafts = dict(reply_drafts)
    text = drafts.get(_MORE_EVIDENCE)
    if isinstance(text, str):
        link = shop_url(shop_id)
        if link not in text:
            drafts[_MORE_EVIDENCE] = f"{text} Link: {link}"
    return drafts
