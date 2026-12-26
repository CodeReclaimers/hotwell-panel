/**
 * Pure helpers behind the server-described forms (instructor events, procedure
 * parameters) and the wording of the loaded plant.
 */

import type { Fidelity, FormParam } from '../types';

export type FormValues = Record<string, string | number>;

export function defaults(params: FormParam[]): FormValues {
  return Object.fromEntries(params.map((p) => [p.name, p.default]));
}

/** The controls to show: some apply only to one choice of another. */
export function visible(params: FormParam[], values: FormValues): FormParam[] {
  return params.filter((p) =>
    Object.entries(p.when ?? {}).every(([k, v]) => values[k] === v));
}

/** What to send: only the controls on show. An emptied number box is left out,
 *  and the server says what is missing. */
export function collect(params: FormParam[], values: FormValues): FormValues {
  return Object.fromEntries(visible(params, values)
    .filter((p) => values[p.name] !== null && values[p.name] !== undefined)
    .map((p) => [p.name, values[p.name]]));
}

/** `{from}` -> `cp1` in procedure text. */
export function fill(text: string, values: FormValues): string {
  return text.replace(/\{(\w+)\}/g, (whole, k) => (k in values ? String(values[k]) : whole));
}

/** ASTROM_BELL / 3E + SOLAR ... for the status bar. */
export function plantText(f: Fidelity): string {
  const extras = [
    f.level_reads === 'froth' && 'FROTH LEVEL',
    f.economizer && 'ECONOMIZER', f.solar && 'SOLAR', f.battery && 'BATTERY', f.noise && 'NOISE',
  ].filter(Boolean);
  return [`${(f.drum_model || '?').toUpperCase()} / ${f.three_element ? '3E' : '1E'}`,
    ...extras].join(' + ');
}

/** 13.5 -> 13:30, the plant's time of day. */
export function timeOfDay(hour: number): string {
  const minutes = Math.floor(hour * 60 + 1e-6) % 1440;
  return `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`;
}
