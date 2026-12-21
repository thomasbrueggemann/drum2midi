<script lang="ts">
  const PATHS = {
    play: "M6 4.5v11l9-5.5z", pause: "M6.5 4.5v11M13.5 4.5v11", back: "M12 5l-5 5 5 5", plus: "M10 4.5v11M4.5 10h11",
    close: "M5.5 5.5l9 9M14.5 5.5l-9 9", undo: "M7.5 4.5L4 8l3.5 3.5M4.5 8h7a4 4 0 010 8H9", redo: "M12.5 4.5L16 8l-3.5 3.5M15.5 8h-7a4 4 0 000 8H11",
    start: "M5.5 5v10M14.5 5L8 10l6.5 5z", loop: "M5 10V8.5A2.5 2.5 0 017.5 6H15l-2.5-2.5M15 10v1.5a2.5 2.5 0 01-2.5 2.5H5l2.5 2.5",
    minus: "M4.5 10h11",
  };
  let { name }: { name: keyof typeof PATHS } = $props();
</script>

<svg width="18" height="18" viewBox="0 0 20 20" fill={name === "play" ? "currentColor" : "none"} stroke="currentColor"
  stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d={PATHS[name]} /></svg>
