<script lang="ts">
  /**
   * The panel selector: one key per operating panel, always in view. Each key
   * carries that panel's alarm: fast flash = unacknowledged, steady =
   * acknowledged and still present, slow flash = cleared, not yet reset; amber
   * for an alarm, red for a trip, with the count and the legend to look at
   * first. The same sequence and colours as the annunciator windows.
   */
  import { annunciator } from '../lib/annunciator.svelte';
  import { store } from '../lib/frame.svelte';
  import { selector, tabAlarm } from '../lib/panels.svelte';

  const panels = $derived(store.hello?.manifest.panels ?? []);
  const current = $derived(selector.current(panels));
  const tabs = $derived(panels.map((p) => ({ panel: p, alarm: tabAlarm(p, annunciator) })));

  function describe(a: ReturnType<typeof tabAlarm>): string {
    if (a.level === 'new') return `${a.fresh} new: ${a.headline}`;
    if (a.level === 'standing') return `${a.standing} acknowledged: ${a.headline}`;
    return a.level === 'cleared' ? a.headline : 'no alarm';
  }
</script>

<div id="panel-tabs" role="tablist" aria-label="Operating panels">
  {#each tabs as { panel, alarm }, i (panel.id)}
    <button class={`panel-tab level-${alarm.level}`} class:trip={alarm.trip}
            class:selected={panel.id === current?.id}
            role="tab" aria-selected={panel.id === current?.id}
            aria-label={`${panel.title}, ${panel.windows === null ? 'all alarms' : describe(alarm)}`}
            data-panel={panel.id} title={`${panel.title} (key ${i + 1})`}
            onclick={() => selector.select(panel.id)}>
      <span class="tab-key">{i + 1}</span>
      <span class="tab-title">{panel.title}</span>
      {#if panel.windows !== null}
        <span class="tab-alarm" class:test={annunciator.lampTest}>
          <span class="tab-count">{alarm.fresh || alarm.standing || ''}</span>
          <span class="tab-headline">{alarm.headline}</span>
        </span>
      {/if}
    </button>
  {/each}
</div>
