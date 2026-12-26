/** The last reading taken at each gauge glass (`event` messages, kind `local`). */

import type { EventMsg, LocalIndicatorSpec } from '../types';

export interface GlassReading {
  t: number;
  value: number | null; // [m]; null when the level is outside the glass
  off_scale: string | null;
  shown: string;
}

export class GlassStore {
  last = $state<Record<string, GlassReading>>({});
  private specs: Record<string, LocalIndicatorSpec> = {};

  install(specs: LocalIndicatorSpec[]): void {
    this.specs = Object.fromEntries(specs.map((s) => [s.name, s]));
    this.last = {};
  }

  spec(name: string): LocalIndicatorSpec | undefined {
    return this.specs[name];
  }

  onEvent(ev: EventMsg): void {
    if (ev.kind !== 'local') return;
    this.last[ev.id] = { t: ev.t, ...(ev.detail as Omit<GlassReading, 't'>) };
  }
}

export const glasses = new GlassStore();
