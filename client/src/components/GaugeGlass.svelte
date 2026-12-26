<script lang="ts">
  /**
   * A gauge glass at the vessel. Unlike every other device on the board it does
   * not update: somebody has to go and look. READ asks for one reading, which
   * stays on the board with its time until the next. It shows the true level,
   * so it settles an argument with a level transmitter.
   */
  import { glasses } from '../lib/glasses.svelte';
  import { fmtT } from '../lib/events.svelte';
  import type { Connection } from '../lib/ws';
  import type { ManifestElement } from '../types';
  import Plate from './Plate.svelte';
  import StationButton from './StationButton.svelte';

  let { element, conn }: { element: ManifestElement; conn: Connection } = $props();

  const name = $derived(element.options.indicator ?? '');
  const spec = $derived(glasses.spec(name));
  const reading = $derived(glasses.last[name] ?? null);

  const tx = $derived(element.x + element.w / 2 - 8);
  const ty = $derived(element.y + 24);
  const th = $derived(element.h - 88);
  /** Water height as a fraction of the visible range; off scale reads full or empty. */
  const frac = $derived.by(() => {
    if (!reading || !spec) return 0;
    if (reading.value === null) return reading.off_scale === 'high' ? 1 : 0;
    return Math.min(Math.max((reading.value - spec.lo) / (spec.hi - spec.lo), 0), 1);
  });
  const normal = $derived(spec ? (0 - spec.lo) / (spec.hi - spec.lo) : 0.5);
</script>

<g class="glass" data-element={element.id} data-indicator={name}>
  <rect x={element.x} y={element.y} width={element.w} height={element.h} rx="2"
        class="station-box" />
  <Plate x={element.x} y={element.y} w={element.w} h={14} text={element.label || name} />
  <rect x={tx} y={ty} width="16" height={th} rx="3" class="glass-tube" />
  <rect x={tx + 2} y={ty + th * (1 - frac)} width="12" height={th * frac} class="glass-water" />
  <line x1={tx - 10} x2={tx + 26} y1={ty + th * (1 - normal)} y2={ty + th * (1 - normal)}
        class="glass-normal" />
  <text x={tx + 29} y={ty + th * (1 - normal) + 3} class="glass-mark">NORM</text>
  <text x={element.x + element.w / 2} y={element.y + element.h - 48} class="glass-reading">
    {reading ? reading.shown : 'NOT READ'}
  </text>
  <text x={element.x + element.w / 2} y={element.y + element.h - 36} class="glass-time">
    {reading ? `AT ${fmtT(reading.t)}` : ''}
  </text>
  <StationButton x={element.x + 24} y={element.y + element.h - 28} w={element.w - 48} h={20}
                 text="READ" cls="read" repeat={false} onpress={() => conn.readLocal(name)} />
</g>
