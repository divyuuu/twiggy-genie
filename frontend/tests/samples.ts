/** Backend answers for the tests: one real dish from the dataset, D0001 at R001. */
import type { Approval, Cart, Choice, Order, Preview, Question, SavedChat } from "@/lib/types";

export const cart = (change: Partial<Cart> = {}): Cart => ({
  restaurant: { id: "R001", name: "Chaat Hub 1" },
  items: [
    {
      dish_id: "D0001",
      name: "Mysore Masala Dosa",
      unit_price: 343,
      quantity: 2,
      line_total: 686,
      veg_type: "veg",
      spice_level: 4,
      allergens: [],
      blocked_reasons: [],
    },
  ],
  total: 686,
  extra_allergens: [],
  max_total: null,
  eta: {
    prep_minutes: 10,
    distance_km: 7.9,
    travel_minutes: 19,
    eta_minutes: 30,
    is_approximate: true,
  },
  ...change,
});

export const EMPTY_CART = cart({ restaurant: null, items: [], total: 0, eta: null });

export const preview = (confirmation_id = "id-1", change: Partial<Preview> = {}): Preview => ({
  ...cart(),
  confirmation_id,
  expires_at: "2026-12-27T12:10:00Z",
  address: { address: "12 Test Road", area: "Indiranagar", city: "Bengaluru", pincode: "560038" },
  approvals_required: [],
  ...change,
});

export const order = (change: Partial<Order> = {}): Order => ({
  order_id: "order-1",
  status: "PLACED",
  can_cancel: true,
  restaurant: { id: "R001", name: "Chaat Hub 1" },
  items: cart().items,
  total: 686,
  eta_minutes: 30,
  address: preview().address,
  placed_at: "2026-12-27T12:00:00Z",
  cancelled_at: null,
  ...change,
});

export const asks = (confirmation_id = "id-1", approvals: Approval[] = []): Question => ({
  kind: approvals.length ? "approval" : "order",
  confirmation_id,
  approvals,
});

/** The app's own words after a preview, as backend/app/agent/texts.py writes them. */
export const SUMMARY =
  "Here is your order from Chaat Hub 1:\n- 2 x Mysore Masala Dosa: Rs 686\nTotal: Rs 686\n" +
  "To 12 Test Road, Indiranagar, Bengaluru, in about 30 minutes.\n\n" +
  "Shall I place this order? Say yes, or press Confirm.";
export const SECOND_QUESTION =
  "Not placed yet. The total is Rs 686, which is above your budget of Rs 500. " +
  "Do you still want it? Say yes again, or press Confirm.";

/** Three options, with made-up numbers. The second one is recommended. */
export const choice = (change: Partial<Choice> = {}): Choice => ({
  choice_id: "choice-1",
  quantity: 2,
  max_total: null,
  cart_restaurant: null,
  options: [1, 2, 3].map((number) => ({
    dish_id: `D000${number}`,
    name: "Veg Hakka Noodles",
    veg_type: "veg",
    price: 200 + number,
    rating: number === 2 ? 4.8 : 4.1,
    eta_minutes: 30 + number,
    restaurant: { id: `R00${number}`, name: `Chaat Hub ${number}` },
    recommended: number === 2,
    reason: number === 2 ? "Highest rated" : null,
  })),
  ...change,
});
export const OPTIONS_TEXT =
  "Here are your options:\n1. Veg Hakka Noodles from Chaat Hub 1: Rs 201\n\n" +
  "Which one would you like?";

export const saved = (change: Partial<SavedChat> = {}): SavedChat => ({
  messages: [],
  waiting_for: null,
  busy: false,
  ...change,
});

export const savedPreview = (id = "id-1", waiting: Question | null = asks(id)): SavedChat =>
  saved({
    messages: [
      {
        text: "two masala dosas",
        reply: `Found it.\n\n${SUMMARY}`,
        card: { type: "preview", data: preview(id) },
      },
    ],
    waiting_for: waiting,
  });
