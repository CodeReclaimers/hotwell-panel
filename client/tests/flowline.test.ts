import { describe, expect, it } from 'vitest';
import { FlowLine, HOLD, smallestFlow, type Flow } from '../src/lib/flowline';

/** Repeatable normal noise. */
function noise(seed: number): () => number {
  let s = seed;
  const u = () => { s = (s * 48271) % 2147483647; return s / 2147483647; };
  return () => Math.sqrt(-2 * Math.log(u())) * Math.cos(2 * Math.PI * u());
}

const TRICKLE = smallestFlow('makeup_flow', 'KLB/HR');
const MAIN = smallestFlow('condensate_flow', 'KLB/HR');
const POWER = smallestFlow('solar_power', 'MW');

function changes(line: FlowLine, readings: number[]): number {
  let last: Flow = line.next(readings[0]);
  let n = 0;
  for (const r of readings.slice(1)) {
    const now = line.next(r);
    if (now !== last) n += 1;
    last = now;
  }
  return n;
}

const round = (v: number, q: number) => Math.round(v / q) * q;

describe('FlowLine', () => {
  it('stays still on the noise of an empty line, over 5 minutes', () => {
    const g = noise(7);
    const n = 6000;
    const water = Array.from({ length: n }, () => Math.max(0, round(0.05 * g(), 0.1)));
    const power = Array.from({ length: n }, () => round(5e4 * g(), 1e5));
    const crossings = water.filter((v, i) => i > 0 && (v > 0.05) !== (water[i - 1] > 0.05));
    console.log(`  the readings cross the limit ${crossings.length} times`);
    expect(crossings.length).toBeGreaterThan(500);
    expect(changes(new FlowLine(TRICKLE), water)).toBe(0);
    expect(changes(new FlowLine(POWER), power)).toBe(0);
  });

  it('stays still on the slow noise of a main line with its pump tripped', () => {
    const g = noise(5);
    const a = Math.exp(-0.05 / 0.5); // correlation time 0.5 s at 20 Hz
    let x = 0;
    const readings = Array.from({ length: 6000 }, () => {
      x = a * x + Math.sqrt(1 - a * a) * 0.3 * g();
      return Math.max(0, round(x, 0.1));
    });
    expect(changes(new FlowLine(TRICKLE), readings)).toBeGreaterThan(20); // why not 0.05
    expect(changes(new FlowLine(MAIN), readings)).toBe(0);
  });

  it('starts, reverses and stops once each when the flow does', () => {
    const g = noise(11);
    const at = (mean: number) => Array.from({ length: 100 }, () => mean + 5e4 * g());
    const line = new FlowLine(POWER);
    expect(changes(line, at(0))).toBe(0);
    expect(changes(line, at(3e6))).toBe(1);
    expect(line.state).toBe('forward');
    expect(changes(line, at(-3e6))).toBe(1);
    expect(line.state).toBe('reverse');
    expect(changes(line, at(0))).toBe(1);
    expect(line.state).toBe('stopped');
  });

  it('changes on the frame that makes HOLD in a row', () => {
    const line = new FlowLine(TRICKLE);
    line.next(0);
    for (let i = 1; i < HOLD; i += 1) expect(line.next(1)).toBe('stopped');
    expect(line.next(1)).toBe('forward');
  });

  it('shows a plain flow at once when just drawn, and not a doubtful one', () => {
    expect(new FlowLine(TRICKLE).next(77)).toBe('forward');
    expect(new FlowLine(POWER).next(-5e6)).toBe('reverse');
    expect(new FlowLine(TRICKLE).next(0.1)).toBe('stopped');
    expect(new FlowLine(POWER).next(undefined)).toBe('stopped');
  });
});
