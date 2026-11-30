"""Seller account endpoints (docs/contracts/api.md section 5, endpoints 1 to 5).

Every route except register and login starts with `require_seller(request)`: the shop is the one in the signed
cookie. No route here, and none that builds on it, reads a shop id from the body, the query or the URL
(docs/contracts/data.md section 4).
"""

from __future__ import annotations

from app import accounts, clock, crypto, login_guard
from app.errors import invalid_credentials, login_locked, unauthenticated, validation_failed
from app.gateway import Request, Response
from app.router import Router
from app.schemas.generated import (
    ApiFieldError,
    SellerLoginRequest,
    SellerProfile,
    SellerRegisterRequest,
    ShopLink,
)
from app.session import require_seller, seller_clear_cookie, seller_set_cookie
from app.signing_key import get_signing_key

router = Router()


@router.post("/api/seller/register")
def register(request: Request) -> Response:
    """Endpoint 1: a new shop and its account, then a session. 409 `phone_taken` if the number is registered."""
    # The email is checked as sent: the schema allows no space in it, and the web trims the field before sending
    # (api.md section 1), so " a@b.vn " is a 400 like any other body that breaks the schema. The names are trimmed
    # below, after the schema, because the schema allows them to have spaces (api.md section 5).
    body = request.parse_body(SellerRegisterRequest)
    # The schema allows a name of spaces only, which would show as a blank shop name on the buyer's page.
    full_name, shop_name = body.full_name.strip(), body.shop_name.strip()
    blank = [
        ApiFieldError(field=name, message_vi="Thiếu thông tin này.")
        for name, text in (("full_name", full_name), ("shop_name", shop_name))
        if not text
    ]
    if blank:
        raise validation_failed(blank)
    key = get_signing_key()  # before anything is written: with no key there is no session, so no account either
    shop_id = accounts.create_seller(
        phone=body.phone,
        full_name=full_name,
        email=body.email,
        shop_name=shop_name,
        password_hash=crypto.hash_password(body.password),
    )
    profile = SellerProfile(
        shop_id=shop_id,
        shop_name=shop_name,
        full_name=full_name,
        phone=body.phone,
        email=body.email,
        shop_url=accounts.shop_url(shop_id),
        is_demo=False,
    )
    return Response.json(profile, 201, cookies=[seller_set_cookie(shop_id, key=key, now_s=clock.epoch_s())])


@router.post("/api/seller/login")
def login(request: Request) -> Response:
    """Endpoint 2: phone and password. A wrong phone and a wrong password get the same 401, and take as long."""
    body = request.parse_body(SellerLoginRequest)
    key = get_signing_key()
    phone_hash = crypto.keyed_hash(key, body.phone)
    attempt = login_guard.count_attempt(phone_hash, clock.epoch_s())  # 429 here when the phone is locked
    account = accounts.find_account(body.phone)
    # With no account the check still runs, once, against a stand-in: the answer must not come back faster for a
    # phone number nobody registered.
    stored = account.password_hash if account is not None else crypto.DUMMY_PASSWORD_HASH
    password_ok = crypto.verify_password(body.password, stored)
    if account is None or not password_ok:
        if attempt >= login_guard.MAX_ATTEMPTS:
            raise login_locked(login_guard.LOCK_S)
        raise invalid_credentials()
    login_guard.forget(phone_hash)
    profile = accounts.profile_of(account)
    return Response.json(profile, cookies=[seller_set_cookie(account.shop_id, key=key, now_s=clock.epoch_s())])


@router.post("/api/seller/logout")
def logout(request: Request) -> Response:
    """Endpoint 3: remove the cookie. Like every seller endpoint but register and login it needs a valid session
    (api.md section 5); without one it is 401 and sends no `Set-Cookie`.

    That also keeps another site from logging a seller out: logout reads no body, so the "JSON only" rule does not
    stop a plain form POST to this URL, and a browser accepts a `Set-Cookie` that answers a top-level navigation. But
    it does not send a SameSite=Lax cookie with a cross-site POST, so such a request has no session and is refused.
    Nothing is revoked on the server: the session is the signed cookie itself.
    """
    require_seller(request)
    return Response.no_content(cookies=[seller_clear_cookie()])


@router.get("/api/seller/me")
def get_me(request: Request) -> Response:
    """Endpoint 4: the profile of the logged-in seller."""
    return Response.json(accounts.profile_for_shop(require_seller(request)))


@router.get("/api/seller/shop-link")
def get_shop_link(request: Request) -> Response:
    """Endpoint 5: the fixed link of the shop, which the web app turns into a QR code."""
    shop_id = require_seller(request)
    if not accounts.shop_exists(shop_id):
        raise unauthenticated()
    return Response.json(ShopLink(shop_id=shop_id, shop_url=accounts.shop_url(shop_id)))
