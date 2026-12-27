<script lang="ts">
  /**
   * The spring-return handle shared by the pump switches and the breakers
   * (§6.2): throw it left or right of centre and release; the action fires
   * **on release**, as a real spring-return switch does. Mouse (click-and-hold
   * left/right of the pivot) or keyboard (focus, hold Left or Right arrow).
   */
  let { x, y, w, left, right, label, onleft, onright }: {
    x: number; y: number; w: number; left: string; right: string; label: string;
    onleft: () => void; onright: () => void;
  } = $props();

  const THROW_DEG = 38;
  const cx = $derived(x + w / 2);
  const pivotY = $derived(y + 52);

  type Pos = 'left' | 'centre' | 'right';
  let pos = $state<Pos>('centre');

  const throwDeg = $derived(pos === 'right' ? THROW_DEG : pos === 'left' ? -THROW_DEG : 0);

  function release(): void {
    const thrown = pos;
    pos = 'centre';
    if (thrown === 'right') onright();
    else if (thrown === 'left') onleft();
  }

  function onMouseDown(ev: MouseEvent): void {
    const box = (ev.currentTarget as SVGRectElement).getBoundingClientRect();
    pos = ev.clientX < box.left + box.width / 2 ? 'left' : 'right';
  }

  function onKeyDown(ev: KeyboardEvent): void {
    if (ev.repeat) return;
    if (ev.key === 'ArrowLeft') { pos = 'left'; ev.preventDefault(); }
    else if (ev.key === 'ArrowRight') { pos = 'right'; ev.preventDefault(); }
  }

  function onKeyUp(ev: KeyboardEvent): void {
    if (ev.key === 'ArrowLeft' || ev.key === 'ArrowRight') {
      release();
      ev.preventDefault();
    }
  }
</script>

<!-- Engraved legend, either side of the pivot boss. -->
<text x={x + 6} y={pivotY + 5} class="grip-legend">{left}</text>
<text x={x + w - 6} y={pivotY + 5} class="grip-legend end">{right}</text>

<g class="grip-handle" transform={`rotate(${throwDeg} ${cx} ${pivotY})`}>
  <circle {cx} cy={pivotY} r="8" class="grip-boss" />
  <!-- The grip itself: a stubby pistol shape pointing up from the boss. -->
  <path class="grip-lever"
        d={`M ${cx - 4} ${pivotY} L ${cx - 5} ${pivotY - 16} `
           + `Q ${cx} ${pivotY - 22} ${cx + 5} ${pivotY - 16} `
           + `L ${cx + 4} ${pivotY} Z`} />
</g>

<!-- A transparent hit area split left/right of the pivot. -->
<rect {x} y={y + 26} width={w} height="40"
      class="grip-hit" tabindex="0" role="button" aria-label={label}
      onmousedown={onMouseDown}
      onmouseup={release}
      onmouseleave={release}
      onkeydown={onKeyDown}
      onkeyup={onKeyUp}
      onblur={release} />
