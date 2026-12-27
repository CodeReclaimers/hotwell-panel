<script lang="ts">
  /**
   * Pistol-grip pump switch (§6.2): three-position, spring-return-to-centre,
   * START / NORM / STOP. The handle itself is SwitchHandle.
   *
   * Lamps read from `indications`, which phase 1 guarantees honest: green =
   * running, red = stopped, amber = tripped — Alan's operator convention
   * (red = off for pumps; §10, flipped 2026-08-30).
   */
  import { store } from '../lib/frame.svelte';
  import type { Connection } from '../lib/ws';
  import type { ManifestElement } from '../types';
  import Plate from './Plate.svelte';
  import SwitchHandle from './SwitchHandle.svelte';

  let { element, conn }: { element: ManifestElement; conn: Connection } = $props();

  const o = $derived(element.options);
  const lampClass = $derived.by(() => {
    if (!store.frame) return 'lamp-lens';
    const running = store.indication(o.running_indication ?? '');
    const tripped = store.indication(o.tripped_indication ?? '');
    return `lamp-lens ${tripped ? 'amber' : running ? 'green' : 'red'}`;
  });

  function send(action: string | undefined): void {
    if (action) conn.action({ [action]: true });
  }
</script>

<g class="grip" data-element={element.id} data-pump={o.pump}>
  <Plate x={element.x} y={element.y + element.h - 14} w={element.w} h={14}
         text={element.label || ''} />
  <circle cx={element.x + element.w / 2} cy={element.y + 9} r="7" class={lampClass} />
  <SwitchHandle x={element.x} y={element.y} w={element.w} left="STOP" right="START"
                label={`${element.label} pump control switch`}
                onleft={() => send(o.stop_action)} onright={() => send(o.start_action)} />
</g>
