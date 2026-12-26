/**
 * Which operating panel this window shows, and what every panel's selector tab
 * says about alarms.
 *
 * The panel in view is kept in the page address (`#boiler`), so each operator
 * can have their own browser window on their own panel, and a reload stays put.
 *
 * `tabAlarm` is pure and tested on its own. It reads the same window state the
 * annunciator draws from, so a tab and its panel cannot disagree. A panel that
 * repeats every window (the unit overview: `windows` null) gets no alarm of its
 * own: it would light for all of them and say nothing about where to go.
 */

import type { ManifestPanel } from '../types';
import { FAST, SLOW, STEADY } from './annunciator.svelte';
import type { AnnunciatorMachine } from './annunciator.svelte';

export interface TabAlarm {
  /** fast flash | steady | slow flash | off, in that order of precedence */
  level: 'new' | 'standing' | 'cleared' | 'none';
  /** any window behind it is trip class */
  trip: boolean;
  /** unacknowledged */
  fresh: number;
  /** acknowledged, condition still present */
  standing: number;
  /** the one to look at first: a trip before an alarm, then the oldest */
  headline: string;
}

export function tabAlarm(panel: ManifestPanel, m: AnnunciatorMachine): TabAlarm {
  const none: TabAlarm = { level: 'none', trip: false, fresh: 0, standing: 0, headline: '' };
  if (panel.windows === null) return none;
  const own = panel.windows.map((id) => m.windows[id]).filter((w) => w !== undefined);
  const items = [
    ...own.filter((w) => w.state === FAST).map((w) => (
      { text: w.spec.legend.join(' '), trip: w.spec.is_trip, seq: w.seq })),
    ...m.notices.filter((n) => panel.trips.includes(n.key)).map((n) => (
      { text: n.text, trip: true, seq: n.seq })),
  ];
  const standing = own.filter((w) => w.state === STEADY);
  if (items.length > 0) {
    const [first] = items.sort((a, b) => Number(b.trip) - Number(a.trip) || a.seq - b.seq);
    return {
      level: 'new', trip: items.some((i) => i.trip), fresh: items.length,
      standing: standing.length, headline: first.text,
    };
  }
  if (standing.length > 0) {
    const [first] = [...standing].sort((a, b) =>
      Number(b.spec.is_trip) - Number(a.spec.is_trip) || a.seq - b.seq);
    return {
      level: 'standing', trip: standing.some((w) => w.spec.is_trip), fresh: 0,
      standing: standing.length, headline: first.spec.legend.join(' '),
    };
  }
  const cleared = own.filter((w) => w.state === SLOW);
  if (cleared.length > 0) {
    return { ...none, level: 'cleared', headline: `${cleared.length} CLEARED` };
  }
  return none;
}

export class PanelSelector {
  private wanted = $state(location.hash.slice(1));

  /** The panel in view. Falls back to the first when the plant lacks the wanted
   *  one, and returns to it when a plant that has it is loaded. */
  current(panels: ManifestPanel[]): ManifestPanel | null {
    return panels.find((p) => p.id === this.wanted) ?? panels[0] ?? null;
  }

  select(id: string): void {
    this.wanted = id;
    history.replaceState(null, '', `#${id}`);
  }

  /** Follow an edited address or a link. */
  fromAddress(): void {
    this.wanted = location.hash.slice(1);
  }
}

export const selector = new PanelSelector();

/** Number keys pick a panel, except while something is being typed or chosen. */
export function panelForKey(ev: KeyboardEvent, panels: ManifestPanel[]): ManifestPanel | null {
  const el = ev.target as Element | null;
  if (ev.ctrlKey || ev.altKey || ev.metaKey || el?.closest?.('input, select, textarea')) return null;
  return /^[1-9]$/.test(ev.key) ? panels[Number(ev.key) - 1] ?? null : null;
}
