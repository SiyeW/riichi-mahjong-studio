import { normalizeTileFamily } from '../tileNotation.ts'

type Meld = Record<string, unknown>

/** Separate tiles supplied from hand from the one already counted in the river. */
export function meldTiles(meld: Meld, actor: number, history?: readonly Meld[]) {
  const held = Array.isArray(meld.consumed)
    ? meld.consumed.filter((tile): tile is string => typeof tile === 'string')
    : []
  let called = typeof meld.pai === 'string' ? meld.pai : ''
  let added: string | undefined
  if (meld.type === 'kakan') {
    if (typeof meld.kakan === 'string' && meld.kakan) {
      added = meld.kakan
    } else {
      // Imported MJAI melds use the added tile as pai and may reorder consumed.
      added = called
      const pon = history?.find(action => action.type === 'pon' && Number(action.actor) === actor
        && normalizeTileFamily(action.pai) === normalizeTileFamily(added))
      called = typeof pon?.pai === 'string' ? pon.pai : held.at(-1) || called
    }
    // A pending kan projected onto a pon still has only two hand tiles.
    if (held.length === 3) {
      const index = held.lastIndexOf(called)
      held.splice(index < 0 ? 2 : index, 1)
    }
  }
  return { held, called, added }
}
