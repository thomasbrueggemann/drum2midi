<script lang="ts">
  import { clock, parseClock } from "./format";
  let { label, value, onchange, min = 0, max = Infinity, disabled = false }:
    { label: string; value: number; onchange: (v: number) => void; min?: number; max?: number; disabled?: boolean } = $props();
  function commit(e: Event) {
    const input = e.currentTarget as HTMLInputElement;
    const t = parseClock(input.value);
    if (t !== null) onchange(Math.min(Math.max(t, min), max));
    input.value = clock(value);
  }
</script>

<input class="num" type="text" aria-label={label} value={clock(value)} onchange={commit} {disabled} />

<style>input { width: 76px; text-align: right; }</style>
