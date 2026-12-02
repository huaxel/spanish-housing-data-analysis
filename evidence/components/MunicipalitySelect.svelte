<script context="module">
  export const evidenceInclude = true;
</script>

<script>
  import { onDestroy } from 'svelte';
  import { getInputSetter, getReadonlyInputContext } from '@evidence-dev/sdk/utils/svelte';
  import { Popover } from 'bits-ui';
  import { Command } from 'cmdk-sv';

  export let data;
  export let name;
  export let title;
  export let defaultValue;

  const limit = 30;
  const normalize = (text) => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
  const inputs = getReadonlyInputContext();
  const select = getInputSetter(name);
  // Evidence represents an unset input with a truthy proxy, not undefined.
  if (typeof $inputs[name].value !== 'string') select(defaultValue, defaultValue);

  let open = false;
  let search = '';
  let catalog = [];
  let pending = true;
  let error = false;
  let unsubscribe = () => {};

  $: {
    unsubscribe();
    unsubscribe = data.subscribe(rows => {
      pending = !rows.dataLoaded;
      error = Boolean(rows.error);
      catalog = pending || error ? [] : Array.from(rows, ({ codigo, etiqueta }) => ({
        codigo, etiqueta, text: normalize(etiqueta)
      }));
    });
    data.fetch();
  }
  onDestroy(() => unsubscribe());

  $: selected = catalog.find(row => row.codigo === $inputs[name]?.value);
  $: if (!open) search = '';
  // Search the whole catalogue, but never register a Svelte option for every row.
  $: terms = normalize(search).trim().split(/\s+/).filter(Boolean);
  $: matches = open && terms.length
    ? catalog.filter(row => terms.every(term => row.text.includes(term))).slice(0, limit + 1)
    : selected ? [selected] : [];

  function choose({ codigo, etiqueta }) {
    select(codigo, etiqueta);
    open = false;
  }
</script>

<div class="my-2 mr-2 inline-block max-w-full align-top">
  <Popover.Root bind:open>
    <Popover.Trigger role="combobox"
      class="inline-flex min-h-8 max-w-full items-center gap-2 rounded-md border border-base-300 bg-base-100 px-3 py-1 text-left text-sm font-medium hover:bg-base-200"
      aria-label={selected ? `${title}: ${selected.etiqueta}` : title}>
      <span>{title}{selected ? `: ${selected.etiqueta}` : ''}</span>
      <span aria-hidden="true">▾</span>
    </Popover.Trigger>
    <Popover.Content class="z-50 w-80 max-w-[calc(100vw-1rem)] rounded-md border border-base-300 bg-base-100 shadow-md" align="start" side="bottom" sideOffset={4}>
      <Command.Root shouldFilter={false}>
        <Command.Input class="w-full rounded-t-md border-b border-base-300 bg-transparent px-3 py-2 text-sm"
          placeholder="Nombre, provincia o código INE" aria-label="Buscar municipio" bind:value={search} />
        <Command.List class="max-h-60 overflow-y-auto">
          {#each matches.slice(0, limit) as row (row.codigo)}
            <Command.Item class="cursor-pointer px-3 py-2 text-sm aria-selected:bg-base-200"
              value={row.codigo} onSelect={() => choose(row)}>{row.etiqueta}</Command.Item>
          {/each}
        </Command.List>
        {#if error}
          <p role="alert" class="px-3 py-2 text-sm">No se pudo cargar el catálogo.</p>
        {:else if pending || !matches.length || matches.length > limit}
          <p role="status" class="px-3 py-2 text-sm">
            {pending ? 'Cargando municipios…' : matches.length ? 'Afina la búsqueda para ver otros resultados.' : 'No se encontraron municipios.'}
          </p>
        {/if}
      </Command.Root>
    </Popover.Content>
  </Popover.Root>
</div>
