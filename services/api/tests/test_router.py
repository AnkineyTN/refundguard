"""Router: method + path template with parameters; anything else does not match."""

from __future__ import annotations

import pytest

from app.gateway import Request, Response
from app.router import Router


def ok(_request: Request) -> Response:
    return Response(status=200)


def other(_request: Request) -> Response:
    return Response(status=201)


def test_literal_route_matches_method_and_path() -> None:
    router = Router()
    router.add("GET", "/api/health", ok)
    match = router.resolve("GET", "/api/health")
    assert match is not None
    assert match.route.handler is ok
    assert match.route.pattern == "/api/health"
    assert match.params == {}


def test_wrong_method_does_not_match() -> None:
    router = Router()
    router.add("GET", "/api/health", ok)
    assert router.resolve("POST", "/api/health") is None
    assert router.resolve("DELETE", "/api/health") is None


def test_method_is_case_insensitive() -> None:
    router = Router()
    router.add("get", "/api/health", ok)
    assert router.resolve("GET", "/api/health") is not None
    assert router.resolve("get", "/api/health") is not None


def test_same_path_with_two_methods() -> None:
    router = Router()
    router.add("GET", "/api/x", ok)
    router.add("POST", "/api/x", other)
    get_match, post_match = router.resolve("GET", "/api/x"), router.resolve("POST", "/api/x")
    assert get_match is not None and get_match.route.handler is ok
    assert post_match is not None and post_match.route.handler is other


def test_path_parameter_is_extracted() -> None:
    router = Router()
    router.add("GET", "/api/buyer/shops/{shop_id}", ok)
    match = router.resolve("GET", "/api/buyer/shops/k7m4q2xa")
    assert match is not None
    assert match.params == {"shop_id": "k7m4q2xa"}


def test_several_parameters() -> None:
    router = Router()
    router.add("POST", "/api/buyer/session/beats/{index}/upload-urls", ok)
    router.add("GET", "/api/{kind}/{ref}", other)
    deep = router.resolve("POST", "/api/buyer/session/beats/2/upload-urls")
    assert deep is not None and deep.params == {"index": "2"}
    two = router.resolve("GET", "/api/seller/abc")
    assert two is not None and two.params == {"kind": "seller", "ref": "abc"}


def test_parameter_values_are_percent_decoded() -> None:
    router = Router()
    router.add("GET", "/api/x/{value}", ok)
    match = router.resolve("GET", "/api/x/a%20b%0A")
    assert match is not None
    assert match.params == {"value": "a b\n"}


@pytest.mark.parametrize(
    "path",
    [
        "/api/buyer/shops/",  # empty parameter
        "/api/buyer/shops",  # missing segment
        "/api/buyer/shops/k7m4q2xa/",  # trailing slash
        "/api/buyer/shops/k7m4q2xa/extra",  # extra segment
        "/api/buyer/shops/a/b",  # a parameter is one segment only
        "/x/api/buyer/shops/k7m4q2xa",  # not a prefix match
        "api/buyer/shops/k7m4q2xa",  # no leading slash
        "",
    ],
)
def test_template_does_not_match_other_shapes(path: str) -> None:
    router = Router()
    router.add("GET", "/api/buyer/shops/{shop_id}", ok)
    assert router.resolve("GET", path) is None


def test_literal_parts_are_not_regular_expressions() -> None:
    router = Router()
    router.add("GET", "/api/v1.0/x+y", ok)
    assert router.resolve("GET", "/api/v1.0/x+y") is not None
    assert router.resolve("GET", "/api/v1x0/x+y") is None
    assert router.resolve("GET", "/api/v1.0/xxy") is None


def test_first_registered_route_wins_on_overlap() -> None:
    router = Router()
    router.add("POST", "/api/seller/orders/trial", ok)
    router.add("POST", "/api/seller/orders/{code}", other)
    first = router.resolve("POST", "/api/seller/orders/trial")
    second = router.resolve("POST", "/api/seller/orders/DH-1")
    assert first is not None and first.route.handler is ok
    assert second is not None and second.route.handler is other


def test_decorators_register_by_method() -> None:
    router = Router()

    @router.get("/api/a")
    def get_a(_request: Request) -> Response:
        return Response(status=200)

    @router.post("/api/a")
    def post_a(_request: Request) -> Response:
        return Response(status=201)

    @router.put("/api/b")
    def put_b(_request: Request) -> Response:
        return Response(status=200)

    @router.delete("/api/b")
    def delete_b(_request: Request) -> Response:
        return Response(status=204)

    expected = {
        ("GET", "/api/a"): get_a,
        ("POST", "/api/a"): post_a,
        ("PUT", "/api/b"): put_b,
        ("DELETE", "/api/b"): delete_b,
    }
    for (method, path), handler in expected.items():
        match = router.resolve(method, path)
        assert match is not None and match.route.handler is handler
    # The decorator hands the function back unchanged.
    assert get_a(Request(method="GET", path="/api/a")).status == 200


def test_include_merges_routers_in_order() -> None:
    first, second, combined = Router(), Router(), Router()
    first.add("GET", "/api/one", ok)
    second.add("GET", "/api/two", other)
    combined.include(first)
    combined.include(second)
    assert [route.pattern for route in combined.routes] == ["/api/one", "/api/two"]
    assert combined.resolve("GET", "/api/two") is not None


def test_duplicate_route_is_rejected() -> None:
    router = Router()
    router.add("GET", "/api/x/{id}", ok)
    with pytest.raises(ValueError, match="duplicate"):
        router.add("GET", "/api/x/{id}", other)
    with pytest.raises(ValueError, match="duplicate"):
        router.add("GET", "/api/x/{other_name}", other)  # same shape, different parameter name
    router.add("POST", "/api/x/{id}", other)  # another method is fine


def test_include_rejects_duplicates() -> None:
    first, second = Router(), Router()
    first.add("GET", "/api/x", ok)
    second.add("GET", "/api/x", other)
    with pytest.raises(ValueError, match="duplicate"):
        first.include(second)


@pytest.mark.parametrize(
    "pattern",
    [
        "api/x",  # no leading slash
        "/api/{",  # unbalanced brace
        "/api/x}",
        "/api/{}",  # empty name
        "/api/{1bad}",  # not an identifier
        "/api/a-{id}",  # a parameter is a whole segment
        "/api/{id}/{id}",  # repeated name
    ],
)
def test_bad_patterns_are_rejected(pattern: str) -> None:
    with pytest.raises(ValueError):
        Router().add("GET", pattern, ok)
