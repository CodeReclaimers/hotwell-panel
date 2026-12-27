/**
 * The selector tab's alarm: what an operator is told about a panel they are not
 * looking at. Pure state, over the same machine the windows are drawn from.
 */
import { beforeEach, describe, expect, it } from 'vitest';

import { AnnunciatorMachine } from '../src/lib/annunciator.svelte';
import { collect, fill, plantText, timeOfDay, visible } from '../src/lib/plantform';
import type { AnnunciatorWindowSpec, Fidelity, FormParam, ManifestPanel } from '../src/types';

// panels.svelte.ts reads the page address when loaded; there is no page here.
(globalThis as { location?: unknown }).location ??= { hash: '' };
const { panelForKey, tabAlarm } = await import('../src/lib/panels.svelte');

function spec(id: string, legend: string[], isTrip = false): AnnunciatorWindowSpec {
  return {
    id, legend, signal: 's', op: '<', setpoint: 0, reseat: null, delay: 0,
    latching: false, actions: [], is_trip: isTrip, target: '',
  };
}

function panel(id: string, windows: string[] | null, trips: string[] = []): ManifestPanel {
  return {
    id, title: id, windows, trips, regions: {}, groups: [], mimic: null, elements: [],
    annunciator: { x: 0, y: 0, cols: 1, rows: 1, cell_w: 1, cell_h: 1 },
  };
}

const boiler = panel('boiler', ['LO', 'LOLO', 'P_HI']);
const feed = panel('feed', ['DA_LO'], ['CP1_TRIP']);
const unit = panel('unit', null);
let m: AnnunciatorMachine;

beforeEach(() => {
  m = new AnnunciatorMachine();
  m.install([spec('LO', ['DRUM LEVEL', 'LOW']), spec('LOLO', ['DRUM LEVEL', 'LOW LOW'], true),
    spec('P_HI', ['DRUM PRESS', 'HIGH']), spec('DA_LO', ['DA LEVEL', 'LOW'])]);
});

describe('tabAlarm', () => {
  it('lights only the panel that owns the window', () => {
    m.onAlarm('LO', 'active');
    expect(tabAlarm(boiler, m)).toEqual({
      level: 'new', trip: false, fresh: 1, standing: 0, headline: 'DRUM LEVEL LOW' });
    expect(tabAlarm(feed, m).level).toBe('none');
    expect(tabAlarm(unit, m).level).toBe('none');
  });

  it('names a trip before an alarm, then the oldest', () => {
    m.onAlarm('P_HI', 'active');
    m.onAlarm('LO', 'active');
    expect(tabAlarm(boiler, m).headline).toBe('DRUM PRESS HIGH');
    m.onAlarm('LOLO', 'active');
    const a = tabAlarm(boiler, m);
    console.log(`  ${JSON.stringify(a)}`);
    expect(a).toMatchObject({ headline: 'DRUM LEVEL LOW LOW', trip: true, fresh: 3 });
  });

  it('goes new, standing, cleared, none; a new alarm takes precedence', () => {
    m.onAlarm('LO', 'active');
    m.onAlarm('LO', 'acknowledged');
    expect(tabAlarm(boiler, m)).toMatchObject({ level: 'standing', standing: 1 });
    m.onAlarm('P_HI', 'active');
    expect(tabAlarm(boiler, m)).toMatchObject({ level: 'new', fresh: 1, standing: 1 });
    m.onAlarm('P_HI', 'clear');
    m.onAlarm('LO', 'clear');
    expect(tabAlarm(boiler, m)).toMatchObject({ level: 'cleared', headline: '2 CLEARED' });
    m.reset(['DA_LO']);
    expect(tabAlarm(boiler, m).level).toBe('cleared');
    m.reset(boiler.windows);
    expect(tabAlarm(boiler, m).level).toBe('none');
  });

  it('shows a trip that has no window until acknowledged on its panel', () => {
    m.onTrip('LOLO'); // has a window: that one shows it
    expect(m.notices).toEqual([]);
    m.onTrip('CP1_TRIP:overload');
    expect(tabAlarm(feed, m)).toMatchObject({
      level: 'new', trip: true, headline: 'CP1 TRIP OVERLOAD' });
    m.dropNotices(boiler.trips);
    expect(tabAlarm(feed, m).level).toBe('new');
    m.dropNotices(feed.trips);
    expect(tabAlarm(feed, m).level).toBe('none');
  });

  it('acknowledges only what the panel in view shows', () => {
    m.onAlarm('LO', 'active');
    m.onAlarm('DA_LO', 'active');
    expect(m.flashing(feed.windows)).toEqual(['DA_LO']);
    expect(m.flashing(unit.windows)).toEqual(['LO', 'DA_LO']);
  });
});

describe('calling: what the horn may sound for', () => {
  it('lasts until every window is steady or dark and no trip waits', () => {
    expect(m.calling()).toBe(false);
    m.onAlarm('LO', 'active');
    expect(m.calling()).toBe(true);
    m.onAlarm('LO', 'clear');
    expect(m.calling()).toBe(true); // slow flash: nobody has responded
    m.reset();
    expect(m.calling()).toBe(false);
    m.onAlarm('LO', 'active');
    m.onAlarm('LO', 'acknowledged');
    expect(m.calling()).toBe(false);
    m.onTrip('CP1_TRIP:overload');
    expect(m.calling()).toBe(true);
    m.dropNotices(['CP1_TRIP']);
    expect(m.calling()).toBe(false);
  });
});

describe('panelForKey', () => {
  const key = (k: string, extra = {}) => ({ key: k, target: null, ...extra }) as KeyboardEvent;
  it('takes plain digits that have a panel', () => {
    expect(panelForKey(key('2'), [unit, feed])?.id).toBe('feed');
    expect(panelForKey(key('3'), [unit, feed])).toBeNull();
    expect(panelForKey(key('a'), [unit, feed])).toBeNull();
    expect(panelForKey(key('2', { ctrlKey: true }), [unit, feed])).toBeNull();
  });
});

describe('server-described forms', () => {
  const params: FormParam[] = [
    { name: 'kind', kind: 'choice', choices: ['bias', 'lag'], default: 'bias', unit: '' },
    { name: 'bias', kind: 'number', choices: [], default: 1, unit: 'm', when: { kind: 'bias' } },
    { name: 'tau_s', kind: 'number', choices: [], default: 5, unit: 's', when: { kind: 'lag' } },
  ];
  it('shows and sends only what applies', () => {
    const values = { kind: 'lag', bias: 1, tau_s: 5 };
    expect(visible(params, values).map((p) => p.name)).toEqual(['kind', 'tau_s']);
    expect(collect(params, values)).toEqual({ kind: 'lag', tau_s: 5 });
  });
  it('fills procedure text', () => {
    expect(fill('Start {to}, not {other}', { to: 'cp2' })).toBe('Start cp2, not {other}');
  });
});

describe('status bar wording', () => {
  it('names the plant and the time of day', () => {
    const f = { drum_model: 'two_state', three_element: false, solar: true } as Fidelity;
    expect(plantText(f)).toBe('TWO_STATE / 1E + SOLAR');
    expect(timeOfDay(13.5)).toBe('13:30');
    expect(timeOfDay(23.9999)).toBe('23:59');
  });
});
