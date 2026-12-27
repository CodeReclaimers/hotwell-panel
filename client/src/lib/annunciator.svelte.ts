/**
 * The annunciator ISA-18.1 sequence as a PURE state machine (§7): no DOM, no
 * socket — driven by `event` messages and unit-tested with vitest. The
 * Annunciator component renders windows from this state; flash timing itself
 * is CSS on the wall clock, so flashing continues while the sim is paused.
 *
 * Sequence (§7, exactly the vanilla client's semantics):
 * new alarm → FAST flash (+ horn, wired in main.ts). SILENCE stops the horn,
 * flashing continues. ACK → STEADY (and main.ts sends one `alarm.ack` per
 * flashing id — the core tracks acknowledged state). Condition clears while
 * lit → SLOW flash ("ringback" simplified: slow-flash until RESET), then off.
 * LAMP TEST lights every window while held. First-out carries inverted colors
 * and a corner tag.
 */

import type { AlarmState, AnnunciatorWindowSpec } from '../types';

export const DARK = 'dark';
export const FAST = 'fast'; // new alarm: fast flash + horn
export const STEADY = 'steady'; // acknowledged, condition still present
export const SLOW = 'slow'; // condition cleared while lit (ringback)

export type WindowState = typeof DARK | typeof FAST | typeof STEADY | typeof SLOW;

export interface WindowRecord {
  spec: AnnunciatorWindowSpec;
  state: WindowState;
  firstOut: boolean;
  /** order of activation, so a tab can name the oldest */
  seq: number;
}

/** A trip hotwell reports by a label with no window (CP1_TRIP:overload). Its
 *  panel's tab shows it until ACKNOWLEDGE is pressed there. */
export interface TripNotice {
  key: string; // the label up to the ':', as the manifest lists it
  text: string;
  seq: number;
}

/** Class list for a window's outer group — matches the CSS contract. */
export function groupClasses(w: WindowRecord, lampTest: boolean): string {
  const cls = ['ann-window-group'];
  if (lampTest || w.state !== DARK) cls.push('lit');
  if (w.state === FAST) cls.push('flash-fast');
  if (w.state === SLOW) cls.push('flash-slow');
  if (w.firstOut) cls.push('first-out');
  return cls.join(' ');
}

/** Class list for the window rect itself. */
export function windowClasses(w: WindowRecord, lampTest: boolean): string {
  const lit = lampTest || w.state !== DARK;
  return `ann-window${lit ? ' lit' : ''}${w.spec.is_trip ? ' trip' : ''}`;
}

export class AnnunciatorMachine {
  /** id -> record, in protection-table order (insertion order preserved). */
  windows = $state<Record<string, WindowRecord>>({});
  notices = $state<TripNotice[]>([]);
  lampTest = $state(false);
  private seq = 0;

  /** Build the window set from the hello's protection-table list. */
  install(specs: AnnunciatorWindowSpec[]): void {
    const next: Record<string, WindowRecord> = {};
    for (const spec of specs) {
      next[spec.id] = { spec, state: DARK, firstOut: false, seq: 0 };
    }
    this.windows = next;
    this.notices = [];
    this.lampTest = false;
  }

  /** Apply an alarm transition from an `event` message. */
  onAlarm(id: string, alarmState: string): void {
    const w = this.windows[id];
    if (!w) return; // not a windowed condition
    if (alarmState === 'active') {
      // Re-activating a window that was ringing back starts the sequence over.
      w.state = FAST;
      w.seq = this.seq += 1;
    } else if (alarmState === 'acknowledged') {
      w.state = STEADY;
    } else if (alarmState === 'clear') {
      // Cleared while lit: slow-flash until RESET (§7 ringback).
      w.state = w.state === DARK ? DARK : SLOW;
    }
  }

  /** A first-out label. Ignored when it has a window: that one shows it. */
  onTrip(label: string): void {
    if (this.windows[label]) return;
    const [key, reason] = label.split(':');
    const text = [key, reason].filter(Boolean).join(' ').replaceAll('_', ' ');
    this.notices.push({ key, text: text.toUpperCase(), seq: this.seq += 1 });
  }

  /** Mark the initiating window of a trip sequence (§7 first-out).
   *  Returns false when the label has no window (e.g. CP1_TRIP:overload). */
  setFirstOut(id: string): boolean {
    const w = this.windows[id];
    if (!w) return false;
    w.firstOut = true;
    return true;
  }

  /** RESET: drop ringing-back windows to dark and clear first-out tags, on the
   *  given windows (null = all). */
  reset(ids: string[] | null = null): void {
    for (const [id, w] of Object.entries(this.windows)) {
      if (ids !== null && !ids.includes(id)) continue;
      if (w.state === SLOW) w.state = DARK;
      w.firstOut = false;
    }
  }

  /** LAMP TEST lights every window while held (§7). */
  setLampTest(on: boolean): void {
    this.lampTest = Boolean(on);
  }

  /** Ids currently flashing among the given windows (null = all): what an
   *  ACKNOWLEDGE button should acknowledge. */
  flashing(ids: string[] | null = null): string[] {
    return Object.entries(this.windows)
      .filter(([id, w]) => w.state === FAST && (ids === null || ids.includes(id)))
      .map(([id]) => id);
  }

  /** Is anything still flashing, on any panel, or a trip notice waiting? The
   *  horn must not outlast this. A window that cleared by itself counts: nobody
   *  has responded to it yet. */
  calling(): boolean {
    return this.notices.length > 0 || Object.values(this.windows)
      .some((w) => w.state === FAST || w.state === SLOW);
  }

  /** ACKNOWLEDGE also takes in the window-less trips (null = all). */
  dropNotices(keys: string[] | null = null): void {
    this.notices = keys === null ? [] : this.notices.filter((n) => !keys.includes(n.key));
  }

  /**
   * Adopt frame alarm state wholesale. Events are the primary driver, but a
   * client that connects mid-casualty has missed them, so the first frame
   * after a hello seeds the array.
   */
  seedFromFrame(alarms: Record<string, AlarmState>): void {
    for (const [id, w] of Object.entries(this.windows)) {
      const st = alarms[id];
      w.state = st === 'active' ? FAST
        : st === 'acknowledged' ? STEADY
          : (w.state === SLOW ? SLOW : DARK);
    }
  }

  count(): number {
    return Object.keys(this.windows).length;
  }
}

export const annunciator = new AnnunciatorMachine();
