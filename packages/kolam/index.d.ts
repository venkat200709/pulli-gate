export type Point = [number, number];
export type Arc = { dot: number; pts: [Point, Point, Point, Point] };
export function kolam(count: number, seed: number): { dots: Point[]; arcs: Arc[]; loops: number };
