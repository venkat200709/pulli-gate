import assert from "node:assert/strict";
import { test } from "node:test";
import { kolam } from "./kolam.js";

const same = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1]) < 1e-9;

test("every pattern is one closed line with four arcs per dot", () => {
  for (let count = 1; count <= 80; count++) {
    for (let seed = 1; seed <= 25; seed++) {
      const { dots, arcs, loops } = kolam(count, seed);
      assert.equal(loops, 1);
      assert.equal(dots.length, count);
      const owned = Array(count).fill(0);
      arcs.forEach(({ dot }) => owned[dot]++);
      assert.ok(owned.every((n) => n === 4), `${count} dots, seed ${seed}`);
      assert.ok(arcs.every(({ pts }, i) => same(pts[3], arcs[(i + 1) % arcs.length].pts[0])));
    }
  }
});

test("the same seed always gives the same pattern", () => {
  assert.deepEqual(kolam(24, 7), kolam(24, 7));
});
