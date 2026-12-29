import { nextTick, onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue'
import { fittedTableZoom } from './tableGeometry'

export function useTableViewport(options: {
  uiScale: Readonly<Ref<number>>
  zoomStyleTarget: Readonly<Ref<HTMLElement | null>>
  afterLayoutChange: () => void
}) {
  const { uiScale, zoomStyleTarget, afterLayoutChange } = options
  const tableStageEl = ref<HTMLElement | null>(null)
  const tableZoom = ref(1)
  let tableZoomRaf = 0
  let tableZoomPassesPending = 0
  let disposed = false

  // A geometry-only change must not rerender App or rewrite every theme token.
  watch([tableZoom, zoomStyleTarget], ([zoom, target]) => {
    target?.style.setProperty('--zoom', String(zoom))
  }, { flush: 'sync' })

  function scheduleTableZoomRecalc(passes = 12) {
    if (disposed) return
    tableZoomPassesPending = Math.max(tableZoomPassesPending, passes)
    if (tableZoomRaf) return
    tableZoomRaf = window.requestAnimationFrame(() => {
      tableZoomRaf = 0
      recalcTableZoom()
      tableZoomPassesPending = Math.max(0, tableZoomPassesPending - 1)
      if (tableZoomPassesPending > 0) {
        scheduleTableZoomRecalc(tableZoomPassesPending)
      } else {
        tableZoomPassesPending = 0
      }
    })
  }

  function recalcTableZoom() {
    const stage = tableStageEl.value
    if (!stage) return false
    const currentZoom = Math.max(0.1, tableZoom.value)
    const style = window.getComputedStyle(stage)
    const padLeft = parseFloat(style.paddingLeft || '0')
    const padX = padLeft + parseFloat(style.paddingRight || '0')
    const padY = parseFloat(style.paddingTop || '0') + parseFloat(style.paddingBottom || '0')
    const availW = Math.max(0, stage.clientWidth - padX)
    const availH = Math.max(0, stage.clientHeight - padY)
    const contentLeft = stage.getBoundingClientRect().left + padLeft
    const preferredCenter = document.documentElement.clientWidth / 2 - contentLeft

    let nextZoom = currentZoom

    if (availW > 0 && availH > 0) {
      nextZoom = fittedTableZoom(availW, availH)
    }

    if (availW > 0 && availH > 0) {
      const contentScrollW = Math.max(0, stage.scrollWidth - padX)
      const contentScrollH = Math.max(0, stage.scrollHeight - padY)
      const overflowScale = Math.min(
        contentScrollW > 0 ? availW / contentScrollW : 1,
        contentScrollH > 0 ? availH / contentScrollH : 1,
      )
      if (Number.isFinite(overflowScale) && overflowScale > 0 && overflowScale < 1) {
        nextZoom *= overflowScale
      }
    }

    const windowCenter = `${preferredCenter}px`
    if (stage.style.getPropertyValue('--window-center-in-table-stage') !== windowCenter) {
      stage.style.setProperty('--window-center-in-table-stage', windowCenter)
    }

    if (Math.abs(nextZoom - tableZoom.value) > 0.0001) {
      tableZoom.value = nextZoom
      return true
    }
    return false
  }

  const handleWindowResize = () => scheduleTableZoomRecalc()

  watch(tableStageEl, (stage, _previous, onCleanup) => {
    if (!stage) return
    scheduleTableZoomRecalc()
    const observer = new ResizeObserver(handleWindowResize)
    observer.observe(stage)
    onCleanup(() => observer.disconnect())
  }, { flush: 'post' })

  watch(uiScale, async () => {
    await nextTick()
    if (disposed) return
    scheduleTableZoomRecalc()
    afterLayoutChange()
  })

  onMounted(() => {
    window.addEventListener('resize', handleWindowResize)
    scheduleTableZoomRecalc()
  })

  onBeforeUnmount(() => {
    disposed = true
    window.removeEventListener('resize', handleWindowResize)
    if (tableZoomRaf) {
      cancelAnimationFrame(tableZoomRaf)
      tableZoomRaf = 0
    }
    tableZoomPassesPending = 0
  })

  return {
    tableStageEl,
    tableZoom,
    scheduleTableZoomRecalc,
  }
}
