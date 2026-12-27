<script lang="ts">
  /**
   * Breaker: a lens and OPEN/CLOSED always, plus an OPEN / CLOSE switch handle
   * when the manifest says it is controllable. The generator output breaker is
   * indication-only (it opens on a turbine trip and is not an operator control,
   * D10), so it has no handle.
   */
  import { store } from '../lib/frame.svelte';
  import type { Connection } from '../lib/ws';
  import type { ManifestElement } from '../types';
  import Plate from './Plate.svelte';
  import SwitchHandle from './SwitchHandle.svelte';

  let { element, conn }: { element: ManifestElement; conn: Connection } = $props();

  const o = $derived(element.options);
  const cx = $derived(element.x + element.w / 2);
  const closed = $derived(store.frame ? store.indication(o.indication ?? '') : null);
  const lensClass = $derived(
    `breaker-lens${closed === null ? '' : closed ? ' closed' : ' open'}`);
  const stateText = $derived(closed === null ? '—' : closed ? 'CLOSED' : 'OPEN');

  function send(close: boolean): void {
    if (o.action) conn.action({ [o.action]: close });
  }
</script>

<g class="breaker" data-element={element.id}>
  <Plate x={element.x} y={element.y + element.h - 14} w={element.w} h={14}
         text={element.label || ''} />
  {#if o.controllable}
    <!-- Lens and state side by side, clear of the handle below. -->
    <rect x={element.x + 12} y={element.y + 2} width="28" height="16" rx="2"
          class={lensClass} />
    <text x={element.x + 66} y={element.y + 13} class="breaker-state">{stateText}</text>
    <SwitchHandle x={element.x} y={element.y} w={element.w} left="OPEN" right="CLOSE"
                  label={`${element.label} breaker control switch`}
                  onleft={() => send(false)} onright={() => send(true)} />
  {:else}
    <rect x={cx - 18} y={element.y + 8} width="36" height="24" rx="2"
          class={lensClass} />
    <text x={cx} y={element.y + 44} class="breaker-state">{stateText}</text>
  {/if}
</g>
