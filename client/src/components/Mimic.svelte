<script lang="ts">
  /**
   * The panel's hand-authored mimic (§2, §6): one file of `mimics/`, named by
   * the manifest, inlined verbatim via `{@html}`. The drawing is opaque data;
   * its nodes declare `data-*` hooks and this component drives their classes
   * from frames; nothing animates by itself (§6.2).
   *
   * The imperative class toggling is deliberate: the SVG is authored outside
   * Svelte, so a single `$effect` keyed on the frame is the honest interface
   * to it — the same contract the vanilla client had.
   */
  import { FlowLine, smallestFlow } from '../lib/flowline';
  import { store } from '../lib/frame.svelte';

  let { name }: { name: string } = $props();

  const DRAWINGS = import.meta.glob<string>('../mimics/*.svg', {
    query: '?raw', import: 'default', eager: true,
  });
  const drawing = $derived(DRAWINGS[`../mimics/${name}.svg`] ?? '');

  /** A valve reads open once it is off its seat by more than this. */
  const SEATED = 0.01;

  let host: SVGGElement | undefined = $state();

  interface Slots {
    pumps: { node: Element; pump: string }[];
    indications: { node: Element; key: string; base: string }[];
    flows: { node: Element; signal: string; line: FlowLine }[];
    valves: { node: Element; signal: string }[];
  }
  let slots: Slots | null = null;

  function collect(root: SVGGElement): Slots {
    return {
      pumps: [...root.querySelectorAll('[data-pump]')].map((node) => ({
        node, pump: node.getAttribute('data-pump')!,
      })),
      indications: [...root.querySelectorAll('[data-indication]')].map((node) => ({
        node,
        key: node.getAttribute('data-indication')!,
        base: (node.getAttribute('class') ?? '').split(' ')
          .filter((c) => c !== 'on' && c !== 'closed').join(' '),
      })),
      flows: [...root.querySelectorAll('[data-flow]')].map((node) => {
        const signal = node.getAttribute('data-flow')!;
        return { node, signal, line: new FlowLine(smallestFlow(signal, store.units[signal]?.unit)) };
      }),
      valves: [...root.querySelectorAll('[data-valve]')].map((node) => ({
        node, signal: node.getAttribute('data-valve')!,
      })),
    };
  }

  // Optional equipment: what the loaded plant does not have is not drawn.
  $effect(() => {
    if (!host) return;
    for (const node of host.querySelectorAll('[data-requires]')) {
      const fitted = Boolean(store.hello?.fidelity[node.getAttribute('data-requires')!]);
      (node as SVGElement).style.display = fitted ? '' : 'none';
    }
  });

  $effect(() => {
    const f = store.frame; // reactive dependency: re-run per frame
    if (!host) return;
    slots ??= collect(host);
    if (!f) return;
    for (const p of slots.pumps) {
      const running = store.indication(`${p.pump}_running`);
      const tripped = store.indication(`${p.pump}_tripped`);
      p.node.setAttribute(
        'class', `pump${running ? ' running' : ''}${tripped ? ' tripped' : ''}`);
    }
    for (const m of slots.indications) {
      const on = store.indication(m.key);
      m.node.setAttribute('class', on
        ? `${m.base} ${m.node.classList.contains('breaker-sym') ? 'closed' : 'on'}` : m.base);
    }
    // Marching dashes only where flow is actually moving (§6.2).
    for (const fl of slots.flows) {
      const flow = fl.line.next(f.values[fl.signal]);
      fl.node.classList.toggle('flowing', flow !== 'stopped');
      fl.node.classList.toggle('reverse', flow === 'reverse');
    }
    for (const vl of slots.valves) {
      const open = (f.values[vl.signal] ?? 0) > SEATED;
      vl.node.classList.toggle('open', open);
      vl.node.classList.toggle('shut', !open);
    }
  });
</script>

<g bind:this={host}>{@html drawing}</g>
