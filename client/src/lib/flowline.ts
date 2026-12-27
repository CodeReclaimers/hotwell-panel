/**
 * When a flow line on the mimic marches, and which way. Readings carry noise,
 * so a line with no flow in it reads a little above and below zero; judged
 * frame by frame it flickers. A line changes only when HOLD frames in a row
 * agree on the change. Gauges, lamps and alarms do not go through this.
 */

export type Flow = 'stopped' | 'forward' | 'reverse';

/** Frames in a row; half a second of wall time at the 20 Hz frame rate. */
export const HOLD = 10;

/** Smallest reading that counts as moving, in the signal's SI unit, against
 *  the noise of src/hotwell_panel/noise.py. Makeup and spill trickle at a
 *  fraction of a kg/s with 0.05 of noise; the main flows are near 80 kg/s with
 *  0.3, slow enough to stay on one side for HOLD frames; power has 0.05 MW. */
const MIN_TRICKLE = 0.05; // kg/s
const MIN_FLOW = 1; // kg/s
const MIN_POWER = 0.25e6; // W

export function smallestFlow(signal: string, unit: string | undefined): number {
  if (unit === 'MW') return MIN_POWER;
  return signal === 'makeup_flow' || signal === 'spill_flow' ? MIN_TRICKLE : MIN_FLOW;
}

export class FlowLine {
  state: Flow = 'stopped';
  private agree = 0;
  private pending: Flow = 'stopped';
  private started = false;

  constructor(private readonly min: number) {}

  next(value: number | undefined): Flow {
    const v = value ?? 0;
    const seen: Flow = Math.abs(v) <= this.min ? 'stopped' : v < 0 ? 'reverse' : 'forward';
    if (!this.started) {
      // Just drawn (a panel switch): show a plain flow at once, but leave a
      // reading that could be noise to the rule below.
      this.started = true;
      if (Math.abs(v) > 5 * this.min) this.state = seen;
    }
    this.agree = seen === this.pending ? this.agree + 1 : 1;
    this.pending = seen;
    if (this.agree >= HOLD) this.state = seen;
    return this.state;
  }
}
