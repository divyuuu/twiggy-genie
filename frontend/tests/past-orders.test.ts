import { expect, it } from "vitest";
import { describeStep } from "@/lib/steps";

const step = { id: 1, at: 0, tool: "past_orders", input: {} };

it("says that Genie looks at the past orders", () => {
  expect(describeStep(step)).toBe("Looking at your past orders");
  const output = { orders: [], usual: null };
  expect(describeStep({ ...step, ok: true, output })).toBe("Looked at your past orders");
});
