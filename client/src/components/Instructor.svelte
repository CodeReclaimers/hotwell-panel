<script module lang="ts">
  // Which tab of the drawer is open survives the per-hello remount: LOAD and
  // RESET must not slam it.
  let open = $state<'' | 'instructor' | 'procedures'>('');
</script>

<script lang="ts">
  /**
   * The drawer under the board: the instructor station (§9) and the procedure
   * book. Plain HTML with modern flat styling, not SVG benchboard: it is out of
   * the fiction, and looking like part of the 1970s board would be a lie about
   * what the player is touching (§9, §10).
   *
   * The event form is drawn from the list the server sends for the loaded plant
   * (injection.py), so a fault hotwell adds appears here without an edit.
   */
  import * as audio from '../lib/audio';
  import { store } from '../lib/frame.svelte';
  import { collect, defaults } from '../lib/plantform';
  import type { FormValues } from '../lib/plantform';
  import type { Connection } from '../lib/ws';
  import type { Fidelity, FormParam } from '../types';
  import ProcedureBook from './ProcedureBook.svelte';
  import ServerForm from './ServerForm.svelte';

  let { conn }: { conn: Connection } = $props();

  const SPEEDS = [1, 2, 5, 20, 60];

  const hello = store.hello!; // mounted under {#key store.hello} with hello set

  // Form state, initialised from the current hello (remount refreshes it).
  let scenRef = $state(hello.status.scenario_ref || (hello.scenarios[0]?.ref ?? ''));
  let plant = $state<Fidelity>({ ...hello.fidelity });
  // From the server: another window may have changed it.
  const speed = $derived(String(store.frame?.status.speed ?? hello.status.speed));
  let event = $state(hello.injectables[0]?.event ?? '');
  let values = $state<FormValues>(defaults(hello.injectables[0]?.params ?? []));
  let muted = $state(audio.isMuted());

  const form = $derived(hello.injectables.find((f) => f.event === event) ?? null);

  /** A scenario knows the plant it was written for; start from that. */
  function pickScenario(ref: string): void {
    scenRef = ref;
    const listing = hello.scenarios.find((s) => s.ref === ref);
    if (listing) plant = { ...listing.plant };
  }

  function pickEvent(next: string): void {
    event = next;
    values = defaults(hello.injectables.find((f) => f.event === next)?.params ?? []);
  }

  /** Instrument faults are entered in the instrument's own SI unit. */
  function unitOf(p: FormParam): string {
    const units = hello.obs_spec.find((s) => s.name === values['target'])?.units ?? '';
    return p.unit.replace('{unit}', units);
  }

  function load(): void {
    conn.instructor('load_scenario', { ref: scenRef, fidelity: {
      ...$state.snapshot(plant), battery: plant.solar && plant.battery } });
  }

  const auditText = $derived.by(() => {
    const a = store.frame?.audit;
    if (!a) return '—';
    return `mass drift ${(a.mass_drift_frac * 100).toFixed(6)} % | `
      + `energy residual ${(a.energy_residual_frac * 100).toFixed(4)} % | `
      + `relief ${a.relief_kg.toFixed(1)} kg | leak ${a.leak_kg.toFixed(1)} kg | `
      + `makeup ${a.makeup_kg.toFixed(1)} kg | spill ${a.spill_kg.toFixed(1)} kg`;
  });
  const seedText = $derived.by(() => {
    const f = store.frame;
    if (!f) return '—';
    const loads = f.loops.loads_mw ?? {};
    return `seed ${f.status.seed} | tick ${f.status.tick} | ${f.status.state}`
      + ` | missed deadlines ${f.status.missed_deadlines}`
      + ` | loads V ${(loads['vital'] ?? 0).toFixed(1)} / NV `
      + `${(loads['nonvital'] ?? 0).toFixed(1)} MW`;
  });
  const exportText = $derived(store.sessionExported
    ? `wrote ${store.sessionExported.path} — hash ${store.sessionExported.hash.slice(0, 16)}…`
    : '');

  function toggleMute(): void {
    audio.setMuted(!audio.isMuted());
    muted = audio.isMuted();
  }

  function toggle(which: 'instructor' | 'procedures'): void {
    open = open === which ? '' : which;
  }
</script>

<div id="instructor" class:open={open !== ''}>
  <div class="ins-toggles">
    <button class="ins-toggle" class:selected={open === 'instructor'}
            onclick={() => toggle('instructor')}>INSTRUCTOR STATION</button>
    <button class="ins-toggle nop-toggle" class:selected={open === 'procedures'}
            onclick={() => toggle('procedures')}>PROCEDURE BOOK</button>
  </div>
  {#if open === 'procedures'}
    <ProcedureBook {conn} />
  {:else}
  <div class="ins-body">
    <div class="ins-group">
      <h3>SCENARIO AND PLANT</h3>
      <label class="ins-field"><span>scenario</span>
        <select id="ins-scenario" value={scenRef}
                onchange={(e) => pickScenario(e.currentTarget.value)}>
          {#each hello.scenarios as s (s.ref)}
            <option value={s.ref}>
              {`${s.name} (${s.source}${s.self_playing ? ', self-playing' : ''})`}
            </option>
          {/each}
        </select>
      </label>
      <label class="ins-field"><span>drum model</span>
        <select id="ins-drum" bind:value={plant.drum_model}>
          <option value="astrom_bell">Åström–Bell (default)</option>
          <option value="two_state">two-state</option>
        </select>
      </label>
      <label class="ins-field"><span>level control</span>
        <select id="ins-element" bind:value={plant.three_element}>
          <option value={true}>three-element (default)</option>
          <option value={false}>single-element (degraded)</option>
        </select>
      </label>
      <label class="ins-field"><span>level reads</span>
        <select id="ins-level-reads" bind:value={plant.level_reads}>
          <option value="collapsed">water alone (default)</option>
          <option value="froth">froth (shows shrink and swell)</option>
        </select>
      </label>
      <div class="ins-checks">
        <label><input id="ins-economizer" type="checkbox" bind:checked={plant.economizer} />
          economizer</label>
        <label><input id="ins-solar" type="checkbox" bind:checked={plant.solar} />
          solar field</label>
        <label><input id="ins-battery" type="checkbox" disabled={!plant.solar}
                      bind:checked={plant.battery} /> battery</label>
        <label><input id="ins-noise" type="checkbox" bind:checked={plant.noise} />
          instrument and load noise</label>
      </div>
      {#if plant.solar}
        <label class="ins-field"><span>random cloud</span>
          <input id="ins-clouds" type="number" min="0" max="1" step="0.1"
                 bind:value={plant.clouds} /><em>of the light, 0 to 1</em></label>
      {/if}
      {#if plant.solar && plant.battery}
        <label class="ins-field"><span>battery charge</span>
          <input id="ins-charge" type="number" min="0.1" max="0.9" step="0.1"
                 bind:value={plant.battery_charge} /><em>at the start, 0.1 to 0.9</em></label>
      {/if}
      <label class="ins-field"><span>start hour</span>
        <input id="ins-hour" type="number" min="0" max="23.9" step="0.5"
               placeholder="scenario's" bind:value={plant.start_hour} /><em>h</em></label>
      <div class="ins-note">applies on the next LOAD, which builds a new plant</div>
      <div class="ins-row">
        <button id="ins-load" onclick={load}>LOAD</button>
        <button id="ins-reset" onclick={() => conn.instructor('reset')}>RESET</button>
      </div>
    </div>

    <div class="ins-group">
      <h3>TIME</h3>
      <div class="ins-row">
        <button id="ins-run" class="primary" onclick={() => conn.instructor('run')}>RUN</button>
        <button id="ins-freeze" onclick={() => conn.instructor('pause')}>FREEZE</button>
      </div>
      <label class="ins-field"><span>speed</span>
        <select id="ins-speed" value={speed}
                onchange={(e) => conn.instructor('speed', { speed: Number(e.currentTarget.value) })}>
          {#each SPEEDS as s (s)}<option value={String(s)}>{s}x</option>{/each}
        </select>
      </label>
      <div class="ins-note">speed multiplies steps per wall tick; dt is always 0.05 s</div>
    </div>

    <div class="ins-group">
      <h3>CASUALTY INSERTION</h3>
      {#if form}
        <label class="ins-field"><span>event</span>
          <select id="ins-event" value={event} onchange={(e) => pickEvent(e.currentTarget.value)}>
            {#each hello.injectables as f (f.event)}<option value={f.event}>{f.label}</option>{/each}
          </select>
        </label>
        <ServerForm params={form.params} bind:values prefix="ins-p" {unitOf} />
        <div class="ins-row">
          <button id="ins-insert" class="danger" onclick={() => conn.instructor('inject_event',
            { event, params: collect(form.params, $state.snapshot(values)) })}>INSERT</button>
        </div>
      {:else}
        <div class="ins-note">load a scenario first</div>
      {/if}
    </div>

    <div class="ins-group">
      <h3>DIAGNOSTICS</h3>
      <div class="ins-readout" id="ins-audit">{auditText}</div>
      <div class="ins-readout" id="ins-seed">{seedText}</div>
      <div class="ins-row">
        <button id="ins-mute" class:active={muted} onclick={toggleMute}>
          {muted ? 'HORN MUTED' : 'MUTE HORN'}</button>
        <button id="ins-export-btn" onclick={() => conn.instructor('export_session')}>
          EXPORT SESSION</button>
      </div>
      <div class="ins-note" id="ins-export">{exportText}</div>
    </div>
  </div>
  {/if}
</div>
