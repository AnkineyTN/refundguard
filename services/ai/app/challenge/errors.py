"""Errors of the challenge package.

They signal a mistake in the code that calls it or in the deployment (a bad catalog file, a bad
``HIGH_VALUE_ORDER_VND``). A bad answer from the model is never one of them: ``classify`` falls back instead.
"""

from __future__ import annotations


class ChallengeError(ValueError):
    """A challenge cannot be built: template ids that do not fit the beats, a bad location, a bad threshold."""


class CatalogError(ChallengeError):
    """``catalog.json`` is missing, unreadable, or breaks a rule of ``docs/contracts/ai.md`` section 4."""
