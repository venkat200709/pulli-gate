export function kolam(n, seed) {
  let s = seed >>> 0 || 1;
  const rnd = () => ((s ^= s << 13), (s ^= s >>> 17), (s ^= s << 5), (s >>> 0) / 4294967296);
  const c = n % 2 ? 0 : 1;
  const r = Math.ceil(Math.sqrt(n)) + 2;
  const place = (h) => {
    const far = ([x, y]) => (x - c / 2) ** 2 + (y - h / 2) ** 2;
    const half = [];
    for (let y = -r; y <= r; y++) for (let x = c; x <= r; x++) half.push([x, y]);
    half.sort((p, q) => far(p) - far(q) || p[1] - q[1]);
    const out = [];
    for (const [x, y] of half) {
      const pair = x === c - x ? [[x, y]] : [[x, y], [c - x, y]];
      if (out.length + pair.length <= n) out.push(...pair);
    }
    const have = new Set(out.map(String));
    return { out, even: out.filter(([x, y]) => have.has(`${x},${h - y}`)).length };
  };
  const dots = [place(0), place(1)].sort((p, q) => q.even - p.even)[0].out;
  const at = new Map(dots.map(([x, y], i) => [`${x},${y}`, i]));
  const step = [[0, -1], [1, 0], [0, 1], [-1, 0]];
  const near = dots.map(([x, y]) => step.map(([dx, dy]) => at.get(`${x + dx},${y + dy}`) ?? -1));
  const wall = near.map((row) => row.map((j) => j < 0));
  const next = (arc, end) => {
    const i = arc >> 2, k = arc & 3, side = (k + end) & 3;
    if (wall[i][side]) return [i * 4 + ((k + (end ? 1 : 3)) & 3), 1 - end];
    const opp = (side + 2) & 3;
    return [near[i][side] * 4 + (end ? (opp + 3) & 3 : opp), end];
  };
  const trace = () => {
    const seen = new Uint8Array(n * 4), order = [];
    let loops = 0;
    for (let a = 0; a < n * 4; a++) {
      if (seen[a]) continue;
      loops++;
      let arc = a, from = 0;
      while (!seen[arc]) {
        seen[arc] = 1;
        order.push([arc, from]);
        [arc, from] = next(arc, 1 - from);
      }
    }
    return { loops, order };
  };
  const set = (group, v) => group.forEach(([i, k]) => { wall[i][k] = v; wall[near[i][k]][(k + 2) & 3] = v; });
  const mirror = ([i, k]) => {
    const [x, y] = dots[i];
    return k === 2 ? [at.get(`${c - x},${y}`), 2] : [at.get(`${c - x - 1},${y}`), 1];
  };
  const groups = dots.flatMap((_, i) => [1, 2].filter((k) => near[i][k] >= 0).map((k) => [i, k])).map((e) => [e, mirror(e)]);
  for (let i = groups.length - 1; i > 0; i--) {
    const j = Math.floor(rnd() * (i + 1));
    [groups[i], groups[j]] = [groups[j], groups[i]];
  }
  const attempt = (group, limit) => {
    if (group.some(([i, k]) => wall[i][k])) return false;
    set(group, true);
    if (trace().loops <= limit) return true;
    set(group, false);
    return false;
  };
  for (let loops = trace().loops; loops > 1; loops = trace().loops)
    groups.some((g) => attempt(g, loops - 1)) || groups.some(([e]) => attempt([e], loops - 1));
  groups.forEach((g) => rnd() < 0.6 && attempt(g, 1));
  const { loops, order } = trace();
  const arcs = order.map(([arc, from]) => {
    const i = arc >> 2, a = arc & 3, b = (a + 1) & 3;
    const [p, q] = [a, b].map((k) => dots[i].map((v, d) => v + step[k][d] / 2));
    const lean = p.map((v, d) => (q[d] - v) * Math.SQRT2);
    const out = wall[i][a] ? step[b] : lean;
    const into = wall[i][b] ? step[a].map((v) => -v) : lean;
    const pts = [p, p.map((v, d) => v + out[d] * 0.32), q.map((v, d) => v - into[d] * 0.32), q];
    return { dot: i, pts: from ? pts.reverse() : pts };
  });
  return { dots, arcs, loops };
}
