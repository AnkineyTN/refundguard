"""Routing by method and path template, e.g. `GET /api/buyer/shops/{shop_id}`.

A `{name}` is one whole path segment. Routes are tried in the order they were added and the first match wins, so
add a literal route before a parameterized one that could also match it. A path or method that matches nothing is
the caller's `404 not_found`; there is no 405.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import unquote

from app.gateway import Request, Response

Handler = Callable[[Request], Response]


@dataclass(frozen=True, slots=True)
class Route:
    method: str
    pattern: str
    handler: Handler
    regex: re.Pattern[str]

    @property
    def shape(self) -> tuple[str, str]:
        """Method and template with parameter names erased: two routes with one shape would shadow each other."""
        return (self.method, re.sub(r"\{[^/]*\}", "{}", self.pattern))


@dataclass(frozen=True, slots=True)
class RouteMatch:
    route: Route
    params: dict[str, str]


def _compile(pattern: str) -> re.Pattern[str]:
    if not pattern.startswith("/"):
        raise ValueError(f"route pattern must start with '/': {pattern!r}")
    names: set[str] = set()
    parts: list[str] = []
    for segment in pattern.split("/")[1:]:
        if segment.startswith("{") and segment.endswith("}"):
            name = segment[1:-1]
            if not name.isidentifier():
                raise ValueError(f"bad parameter name {segment!r} in {pattern!r}")
            if name in names:
                raise ValueError(f"parameter {name!r} is used twice in {pattern!r}")
            names.add(name)
            parts.append(f"(?P<{name}>[^/]+)")
        elif "{" in segment or "}" in segment:
            raise ValueError(f"a parameter must be a whole path segment in {pattern!r}")
        else:
            parts.append(re.escape(segment))
    return re.compile("/" + "/".join(parts))


class Router:
    def __init__(self) -> None:
        self._routes: list[Route] = []

    @property
    def routes(self) -> tuple[Route, ...]:
        return tuple(self._routes)

    def add(self, method: str, pattern: str, handler: Handler) -> None:
        route = Route(method.upper(), pattern, handler, _compile(pattern))
        self._append(route)

    def _append(self, route: Route) -> None:
        if any(existing.shape == route.shape for existing in self._routes):
            raise ValueError(f"duplicate route: {route.method} {route.pattern}")
        self._routes.append(route)

    def route(self, method: str, pattern: str) -> Callable[[Handler], Handler]:
        """Decorator form of `add`; it returns the function unchanged."""

        def register(handler: Handler) -> Handler:
            self.add(method, pattern, handler)
            return handler

        return register

    def get(self, pattern: str) -> Callable[[Handler], Handler]:
        return self.route("GET", pattern)

    def post(self, pattern: str) -> Callable[[Handler], Handler]:
        return self.route("POST", pattern)

    def put(self, pattern: str) -> Callable[[Handler], Handler]:
        return self.route("PUT", pattern)

    def delete(self, pattern: str) -> Callable[[Handler], Handler]:
        return self.route("DELETE", pattern)

    def include(self, other: Router) -> None:
        """Add every route of `other`, after the routes already here."""
        for route in other.routes:
            self._append(route)

    def resolve(self, method: str, path: str) -> RouteMatch | None:
        wanted = method.upper()
        for route in self._routes:
            if route.method != wanted:
                continue
            found = route.regex.fullmatch(path)
            if found is not None:
                return RouteMatch(route, {name: unquote(value) for name, value in found.groupdict().items()})
        return None
