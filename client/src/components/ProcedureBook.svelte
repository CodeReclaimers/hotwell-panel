<script lang="ts">
  /**
   * The normal operating procedures, as the book on the operators' desk: follow
   * one by hand, or have the background operator carry it out. Texts are
   * hotwell's own; only the names chosen for `{from}`, `{to}` are filled in.
   */
  import { store } from '../lib/frame.svelte';
  import { defaults, fill } from '../lib/plantform';
  import type { FormValues } from '../lib/plantform';
  import type { Connection } from '../lib/ws';
  import ServerForm from './ServerForm.svelte';

  let { conn }: { conn: Connection } = $props();

  const book = store.hello!.procedures; // mounted under {#key store.hello}
  let id = $state(book[0]?.id ?? '');
  let values = $state<FormValues>(defaults(book[0]?.params ?? []));

  const doc = $derived(book.find((p) => p.id === id) ?? null);
  const active = $derived(store.frame?.status.procedure ?? null);
  const inHand = $derived(active?.id === id ? active.step : '');

  function open(next: string): void {
    id = next;
    values = defaults(book.find((p) => p.id === next)?.params ?? []);
  }
</script>

<div class="ins-body" id="procedures">
  {#if doc}
    <div class="ins-group">
      <h3>PROCEDURE</h3>
      <label class="ins-field"><span>procedure</span>
        <select id="nop-id" value={id} onchange={(e) => open(e.currentTarget.value)}>
          {#each book as p (p.id)}
            <option value={p.id}>{p.id} {fill(p.title, defaults(p.params))}</option>
          {/each}
        </select>
      </label>
      <ServerForm params={doc.params} bind:values prefix="nop" />
      <div class="ins-row">
        <button id="nop-start" class="primary" onclick={() => conn.instructor(
          'procedure_start', { id, params: $state.snapshot(values) })}>
          HAVE THE OPERATOR DO IT</button>
        <button id="nop-stop" disabled={active === null}
                onclick={() => conn.instructor('procedure_stop')}>TAKE OVER</button>
      </div>
      <div class="ins-readout" id="nop-status">
        {active ? `${active.id} ${active.step}: ${active.text}` : 'operator standing by'}
      </div>
    </div>
    <div class="ins-group wide nop-page">
      <h3>{doc.id} — {fill(doc.title, values)}</h3>
      <p>{fill(doc.purpose, values)}</p>
      {#if doc.applies_when}<p class="nop-when">Applies when: {fill(doc.applies_when, values)}</p>{/if}
      <ol>
        {#each doc.steps as s (s.id)}
          <li class:current={inHand === s.id} data-step={s.id}>
            {fill(s.text, values)}
            {#if s.detail}<small>{fill(s.detail, values)}</small>{/if}
          </li>
        {/each}
      </ol>
      {#if doc.contingencies.length}
        <h3>IF IT DOES NOT GO TO PLAN</h3>
        <ul>
          {#each doc.contingencies as s (s.id)}
            <li class:current={inHand === s.id}>{fill(s.text, values)}</li>
          {/each}
        </ul>
      {/if}
    </div>
  {/if}
</div>
