"""Authenticated REST commerce routes backed by the shared CommerceService."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from app.api.middleware import get_authenticated_uid
from app.models.schemas import (
    AddToCartRequest,
    ApprovalRequest,
    ApprovalResponse,
    Cart,
    Dish,
    Match,
    Order,
    PlaceOrderRequest,
    Profile,
    RestaurantDetail,
)

router = APIRouter(prefix="/api", tags=["commerce"])


@router.get("/profile", response_model=Profile)
def get_profile(request: Request, uid: str = Depends(get_authenticated_uid)) -> Profile:
    return request.app.state.auth_service.get_profile(uid)


@router.post("/auth/revoke")
def revoke_token(request: Request, uid: str = Depends(get_authenticated_uid)) -> dict[str, str]:
    request.app.state.auth_service.revoke_token(uid)
    return {"status": "revoked"}


@router.get("/restaurants", response_model=list[Match] | list[RestaurantDetail])
def list_restaurants(
    request: Request,
    uid: str = Depends(get_authenticated_uid),
    mode: str = Query("search", pattern="^(search|catalog)$"),
    cuisine: str = "",
    veg: bool = False,
    max_price: int | None = None,
    min_rating: float = 0,
    max_eta: int = 180,
    min_spice: int = 0,
    query: str = "",
):
    commerce = request.app.state.commerce_service
    if mode == "catalog":
        return commerce.list_restaurants_catalog(uid, cuisine=cuisine, query=query)
    return commerce.search_restaurants(
        uid,
        cuisine=cuisine,
        veg=veg,
        max_price=max_price,
        min_rating=min_rating,
        max_eta=max_eta,
        min_spice=min_spice,
        query=query,
    )


@router.get("/restaurants/{restaurant_id}/menu", response_model=list[Dish])
def get_menu(
    restaurant_id: str,
    request: Request,
    uid: str = Depends(get_authenticated_uid),
) -> list[Dish]:
    return request.app.state.commerce_service.get_menu(uid, restaurant_id)


@router.get("/cart", response_model=Cart)
def view_cart(request: Request, uid: str = Depends(get_authenticated_uid)) -> Cart:
    return request.app.state.commerce_service.view_cart(uid)


@router.post("/cart/items", response_model=Cart)
def add_to_cart(
    body: AddToCartRequest,
    request: Request,
    uid: str = Depends(get_authenticated_uid),
) -> Cart:
    return request.app.state.commerce_service.add_to_cart(
        uid,
        body.dish_id,
        quantity=body.quantity,
        replace=body.replace,
    )


@router.post("/orders/preview", response_model=Cart)
def preview_order(request: Request, uid: str = Depends(get_authenticated_uid)) -> Cart:
    return request.app.state.commerce_service.preview_order(uid)


@router.post("/orders/approve", response_model=ApprovalResponse)
def approve_order(
    body: ApprovalRequest,
    request: Request,
    uid: str = Depends(get_authenticated_uid),
) -> ApprovalResponse:
    """Out-of-band human approval endpoint (never exposed as an MCP tool)."""
    return request.app.state.commerce_service.approve_order(
        uid,
        body.confirmation_id,
        approve_budget=body.approve_budget,
        confirm_again=body.confirm_again,
    )


@router.post("/orders", response_model=Order)
def place_order(
    body: PlaceOrderRequest,
    request: Request,
    uid: str = Depends(get_authenticated_uid),
) -> Order:
    return request.app.state.commerce_service.place_order(
        uid,
        body.confirmation_id,
        approve_budget=body.approve_budget,
        confirm_again=body.confirm_again,
    )


@router.get("/orders", response_model=list[Order])
def list_orders(request: Request, uid: str = Depends(get_authenticated_uid)) -> list[Order]:
    return request.app.state.commerce_service.list_orders(uid)


@router.get("/orders/{order_id}", response_model=Order)
def track_order(
    order_id: str,
    request: Request,
    uid: str = Depends(get_authenticated_uid),
) -> Order:
    return request.app.state.commerce_service.track_order(uid, order_id)


@router.post("/orders/{order_id}/cancel", response_model=Order)
def cancel_order(
    order_id: str,
    request: Request,
    uid: str = Depends(get_authenticated_uid),
) -> Order:
    return request.app.state.commerce_service.cancel_order(uid, order_id)
