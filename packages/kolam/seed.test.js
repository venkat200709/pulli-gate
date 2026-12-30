import assert from "node:assert/strict";
import { test } from "node:test";
import { seedOf } from "./seed.js";

test("a run always gets the same seed", () => {
  assert.equal(seedOf("k7m2-9xqp"), seedOf("k7m2-9xqp"));
  assert.notEqual(seedOf("k7m2-9xqp"), seedOf("k7m2-9xqq"));
});

test("the seed is an unsigned 32-bit number", () => {
  for (const id of ["", "a", "k7m2-9xqp", "புள்ளி"]) assert.ok(seedOf(id) >= 0 && seedOf(id) < 2 ** 32);
});
