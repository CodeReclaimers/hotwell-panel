<script lang="ts">
  /**
   * Controller stations for the solar field and the battery.
   *
   * Solar: the highest output the inverter may deliver. FULL takes the limit
   * off by raising it to the top of its range.
   *
   * Battery: in AUTO it holds the generator at a target output; in MAN it
   * delivers (+) or takes (-) the set power. Both setpoints are always shown;
   * the core refuses the manual one in AUTO and says so in the event log.
   */
  import { store } from '../lib/frame.svelte';
  import type { Connection } from '../lib/ws';
  import type { ManifestElement } from '../types';
  import Plate from './Plate.svelte';
  import StationButton from './StationButton.svelte';

  let { element, conn }: { element: ManifestElement; conn: Connection } = $props();

  const o = $derived(element.options);
  const isSolar = $derived(o.loop === 'solar');
  const x = $derived(element.x + 10);
  const y = $derived(element.y);
  const step = $derived(o.step_mw ?? 1);

  const limit = $derived(store.frame?.loops.solar?.limit_mw ?? null);
  const battery = $derived(store.frame?.loops.battery ?? null);
  const manual = $derived(battery?.mode === 'manual');

  /** The core's own bounds, from the action schema. */
  function send(key: string | undefined, value: number): void {
    const spec = store.hello?.action_schema.find((a) => a.key === key);
    if (!key || !spec) return;
    const lo = spec.lo ?? -Infinity;
    const hi = spec.hi ?? Infinity;
    conn.action({ [key]: Number(Math.min(Math.max(value, lo), hi).toFixed(3)) });
  }

  /** Lowering from "no limit" starts at what the field makes now, so the first
   *  press already does something. */
  function stepLimit(sign: number): void {
    const now = (store.frame?.values['solar_power'] ?? 0) / 1e6;
    send(o.limit_action, (limit ?? Math.ceil(now)) + sign * step);
  }

  function mode(m: string): void {
    if (o.mode_action) conn.action({ [o.mode_action]: m });
  }

  function mw(v: number | undefined | null): string {
    return v === undefined || v === null ? '—' : v.toFixed(1);
  }
</script>

<g class="station" data-element={element.id} data-loop={o.loop}>
  <rect x={element.x} {y} width={element.w} height={element.h} rx="2" class="station-box" />
  <Plate x={element.x} {y} w={element.w} h={14} text={element.label || (o.loop ?? '')} />
  {#if isSolar}
    <text {x} y={y + 40} class="station-pv">{store.formatted('solar_power')} MW</text>
    <text {x} y={y + 60} class="station-sp station-limit">
      {limit === null || limit >= (o.full_mw ?? 40) ? 'NO LIMIT' : `LIMIT ${limit.toFixed(1)} MW`}
    </text>
    <StationButton {x} y={y + 76} w={54} h={20} text="RAISE" cls="slew"
                   onpress={() => stepLimit(+1)} />
    <StationButton x={x + 60} y={y + 76} w={54} h={20} text="LOWER" cls="slew"
                   onpress={() => stepLimit(-1)} />
    <StationButton x={x + 120} y={y + 76} w={54} h={20} text="FULL" cls="full" repeat={false}
                   onpress={() => send(o.limit_action, o.full_mw ?? 40)} />
  {:else}
    <text {x} y={y + 40} class="station-pv">{store.formatted('battery_power')} MW</text>
    <text x={x + 110} y={y + 40} class="station-sp">
      {(store.displayValue('battery_power') ?? 0) >= 0.15 ? 'DISCHARGING'
        : (store.displayValue('battery_power') ?? 0) <= -0.15 ? 'CHARGING' : 'IDLE'}
    </text>
    <StationButton x={x + 240} y={y + 26} w={60} h={20} text="AUTO" cls="mode" repeat={false}
                   lit={battery !== null && !manual} onpress={() => mode('auto')} />
    <StationButton x={x + 308} y={y + 26} w={60} h={20} text="MAN" cls="mode" repeat={false}
                   lit={manual} onpress={() => mode('manual')} />

    <text {x} y={y + 88} class={`station-meter target${manual ? ' idle' : ''}`}>
      {mw(battery?.gen_target_mw)} MW</text>
    <text {x} y={y + 102} class="station-sp">GENERATOR TARGET (AUTO)</text>
    <StationButton x={x + 240} y={y + 76} w={60} h={20} text="RAISE" cls="slew-target"
                   onpress={() => send(o.target_action, (battery?.gen_target_mw ?? 0) + step)} />
    <StationButton x={x + 308} y={y + 76} w={60} h={20} text="LOWER" cls="slew-target"
                   onpress={() => send(o.target_action, (battery?.gen_target_mw ?? 0) - step)} />

    <text {x} y={y + 138} class={`station-meter power${manual ? '' : ' idle'}`}>
      {mw(battery?.power_mw)} MW</text>
    <text {x} y={y + 152} class="station-sp">BATTERY POWER (MANUAL)</text>
    <StationButton x={x + 240} y={y + 126} w={60} h={20} text="RAISE" cls="slew-power"
                   onpress={() => send(o.power_action, (battery?.power_mw ?? 0) + step)} />
    <StationButton x={x + 308} y={y + 126} w={60} h={20} text="LOWER" cls="slew-power"
                   onpress={() => send(o.power_action, (battery?.power_mw ?? 0) - step)} />
  {/if}
</g>
