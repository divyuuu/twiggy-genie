"""Steps and dishes shared by the ordering tests. Never import app code here."""

from itertools import combinations

import jwt

from tests import dataset
from tests.conftest import JWT_SECRET, error_code, query

HOME = {
    "diet": "nonveg",
    "allergens": [],
    "city": "Bengaluru",
    "area": "Indiranagar",
    "pincode": "560038",
    "address": "Flat 9, Lake View",
}


def add(api, headers, dish_id, quantity=1, **extra):
    body = {"dish_id": dish_id, "quantity": quantity} | extra
    return api.post("/api/cart/items", json=body, headers=headers)


def update(api, headers, dish_id, **changes):
    return api.patch(f"/api/cart/items/{dish_id}", json=changes, headers=headers)


def cart(api, headers):
    return ok(api.get("/api/cart", headers=headers))


def preview(api, headers, **body):
    return api.post("/api/orders/preview", json=body, headers=headers)


def place(api, headers, confirmation_id, **flags):
    body = {"confirmation_id": confirmation_id} | flags
    return api.post("/api/orders", json=body, headers=headers)


def track(api, headers, order_id):
    return api.get(f"/api/orders/{order_id}", headers=headers)


def cancel(api, headers, order_id):
    return api.post(f"/api/orders/{order_id}/cancel", headers=headers)


def save_profile(api, headers, **changes):
    return ok(api.put("/api/profile", json=HOME | changes, headers=headers))


def ok(response):
    assert response.is_success, response.text
    return response.json()


def refused(response, code):
    assert response.status_code in (404, 409, 422), response.text
    assert error_code(response) == code, response.text
    return response.json()["error"]


def quantities(cart_or_order):
    return {item["dish_id"]: item["quantity"] for item in cart_or_order["items"]}


def user_id(headers):
    token = headers["Authorization"].removeprefix("Bearer ")
    return jwt.decode(token, JWT_SECRET, algorithms=["HS256"])["sub"]


def order_count(headers):
    return query("select count(*) from orders where user_id::text = $1", user_id(headers))[0][0]


def open_menus(city="Bengaluru"):
    """The dishes of each open restaurant in this city, as one list per restaurant."""
    return [
        [d for d in dataset.DISHES if d["restaurant_id"] == r["id"]]
        for r in dataset.RESTAURANTS
        if r["city"] == city and r["is_open"]
    ]


def dish_where(test, city="Bengaluru"):
    """The first dish at an open restaurant in this city that passes the test."""
    return next(d for menu in open_menus(city) for d in menu if test(d))


def basket(total, city="Bengaluru"):
    """Two dishes from one restaurant that cost exactly this much, as {dish_id: quantity}."""
    for menu in open_menus(city):
        for first, second in combinations(menu, 2):
            for quantity in range(1, total // first["price"] + 1):
                rest = total - quantity * first["price"]
                if rest and rest % second["price"] == 0:
                    return {first["id"]: quantity, second["id"]: rest // second["price"]}
    raise AssertionError(f"no two dishes cost {total}")


def fill_cart(api, headers, total):
    """Put exactly this much in the cart."""
    for dish_id, quantity in basket(total).items():
        ok(add(api, headers, dish_id, quantity))
    assert cart(api, headers)["total"] == total


def previewed(api, headers, dish_id="D0001", quantity=1):
    """Add one dish and return the confirmation id of its preview."""
    ok(add(api, headers, dish_id, quantity))
    return ok(preview(api, headers))["confirmation_id"]


def ordered(api, headers, dish_id="D0001"):
    """Place an order for one dish and return the order."""
    return ok(place(api, headers, previewed(api, headers, dish_id)))


def login_headers(client, **profile):
    """The conftest login fixture, for a server other than the shared one."""
    body = {"diet": "nonveg", "allergens": []} | profile
    return {"Authorization": f"Bearer {ok(client.post('/api/eval/token', json=body))['token']}"}
