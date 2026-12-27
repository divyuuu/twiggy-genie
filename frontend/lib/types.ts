/** What the backend sends. The same names as in backend/app/services/schemas.py. */

export type Diet = "veg" | "jain" | "eggetarian" | "nonveg";

export type Profile = {
  diet: Diet;
  allergens: string[];
  budget: number | null;
  city: string;
  area: string | null;
  pincode: string | null;
  address: string | null;
  lat: number;
  lng: number;
  location_source: "browser" | "geocoded" | "city_centre";
};

export type OrderItem = {
  dish_id: string;
  name: string;
  unit_price: number;
  quantity: number;
  line_total: number;
};

export type CartItem = OrderItem & {
  veg_type: string;
  spice_level: number;
  allergens: string[];
  blocked_reasons: string[];
};

export type Eta = {
  prep_minutes: number;
  distance_km: number;
  travel_minutes: number;
  eta_minutes: number;
  is_approximate: boolean;
};

export type Address = {
  address: string | null;
  area: string | null;
  city: string;
  pincode: string | null;
};

export type Cart = {
  restaurant: { id: string; name: string } | null;
  items: CartItem[];
  total: number;
  extra_allergens: string[];
  max_total: number | null;
  eta: Eta | null;
};

export type Approval = "over_budget" | "high_value";

export type Preview = Cart & {
  confirmation_id: string;
  expires_at: string;
  address: Address;
  approvals_required: Approval[];
};

export type ApprovalNeeded = {
  confirmation_id: string;
  approvals: Approval[];
  total: number;
  budget: number | null;
};

export type OrderStatus =
  | "PLACED"
  | "ACCEPTED"
  | "PREPARING"
  | "OUT_FOR_DELIVERY"
  | "DELIVERED"
  | "CANCELLED";

export type Order = {
  order_id: string;
  status: OrderStatus;
  can_cancel: boolean;
  restaurant: { id: string; name: string };
  items: OrderItem[];
  total: number;
  eta_minutes: number;
  address: Address;
  placed_at: string;
  cancelled_at: string | null;
};

export type Card =
  | { type: "preview"; data: Preview }
  | { type: "approval"; data: ApprovalNeeded }
  | { type: "order"; data: Order };

/** What Genie is waiting for: exactly what the Confirm button has to send back. */
export type Question = {
  kind: "order" | "approval";
  confirmation_id: string;
  approvals: Approval[];
};

export type ErrorBody = {
  code: string;
  message: string;
  hint: string;
  details?: Record<string, unknown>;
};

export type ToolOutput = Record<string, unknown>;

export type GenieEvent =
  | { name: "text"; data: { text: string } }
  | { name: "tool_start"; data: { id: number; tool: string; input: ToolOutput } }
  | { name: "tool_result"; data: { id: number; tool: string; ok: boolean; output: ToolOutput } }
  | { name: "cart"; data: Cart }
  | { name: "preview"; data: Preview }
  | { name: "approval"; data: ApprovalNeeded }
  | { name: "order"; data: Order }
  | { name: "error"; data: { code: string; message: string } }
  | { name: "done"; data: { waiting_for: Question | null } };

/** GET /api/genie/chat */
export type SavedChat = {
  messages: { text: string; reply: string; card: Card | null }[];
  waiting_for: Question | null;
  busy: boolean;
};
