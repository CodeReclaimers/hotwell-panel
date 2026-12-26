<script lang="ts">
  /** The controls of a form the server described (injection.py, procedures.py). */
  import { visible } from '../lib/plantform';
  import type { FormValues } from '../lib/plantform';
  import type { FormParam } from '../types';

  let { params, values = $bindable(), prefix, unitOf = (p) => p.unit }: {
    params: FormParam[]; values: FormValues; prefix: string;
    unitOf?: (p: FormParam) => string;
  } = $props();
</script>

{#each visible(params, values) as p (p.name)}
  <label class="ins-field"><span>{p.name}</span>
    {#if p.kind === 'choice'}
      <select id={`${prefix}-${p.name}`} bind:value={values[p.name]}>
        {#each p.choices as c (c)}<option value={c}>{c}</option>{/each}
      </select>
    {:else}
      <input id={`${prefix}-${p.name}`} type="number" step="any" bind:value={values[p.name]} />
      <em>{unitOf(p)}</em>
    {/if}
  </label>
{/each}
