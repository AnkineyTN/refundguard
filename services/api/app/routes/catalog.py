"""Seller product and order endpoints (docs/contracts/api.md section 5, endpoints 6 to 12).

Each route starts with `require_seller(request)` and uses the `shop_id` it returns, which is the shop of the signed
cookie. None reads a shop id from the body, the query or the URL (docs/contracts/data.md section 4).
"""

from __future__ import annotations

from app import orders, products, rate_limit
from app.config import get_settings
from app.gateway import Request, Response
from app.router import Router
from app.schemas.generated import OrderCreateRequest, ProductCreateRequest
from app.session import require_seller

router = Router()


@router.post("/api/seller/product-images")
def create_product_image(request: Request) -> Response:
    """Endpoint 6: an image id and a presigned `PUT` URL for one JPEG reference image."""
    shop_id = require_seller(request)
    rate_limit.Holds().reserve(rate_limit.IMAGES, shop_id, get_settings().rate_images_per_shop_day)
    return Response.json(products.new_image_upload(shop_id), 201)


@router.post("/api/seller/products")
def create_product(request: Request) -> Response:
    """Endpoint 7: a product with its name, price and uploaded images."""
    shop_id = require_seller(request)
    body = request.parse_body(ProductCreateRequest)
    return Response.json(products.create_product(shop_id, body), 201)


@router.get("/api/seller/products")
def list_products(request: Request) -> Response:
    """Endpoint 8: the shop's products, newest first."""
    return Response.json(products.list_products(require_seller(request)))


@router.get("/api/seller/order-code-suggestion")
def order_code_suggestion(request: Request) -> Response:
    """Endpoint 9: a free `DH-XXXXXX` order code."""
    return Response.json(orders.suggest_code(require_seller(request)))


@router.post("/api/seller/orders")
def create_order(request: Request) -> Response:
    """Endpoint 10: an order of 1 to 10 lines. 404 `product_not_found`, 409 `order_code_taken`."""
    shop_id = require_seller(request)
    body = request.parse_body(OrderCreateRequest)
    return Response.json(orders.create_from_request(shop_id, body), 201)


@router.post("/api/seller/orders/trial")
def create_trial_order(request: Request) -> Response:
    """Endpoint 11: a trial order of 1 or 2 of the shop's sample products."""
    return Response.json(orders.create_trial_order(require_seller(request)), 201)


@router.get("/api/seller/orders")
def list_orders(request: Request) -> Response:
    """Endpoint 12: the shop's orders, newest first, with the open request of each locked line."""
    return Response.json(orders.list_orders(require_seller(request)))
