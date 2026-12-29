import assert from 'node:assert/strict'

export async function checkAddedKanDisplay(page) {
  const baseline = await page.evaluate(() => {
    const { vm } = window.analysisCheck
    return JSON.parse(JSON.stringify({ table: vm.gameView.table, visibleHands: vm.status.visibleHands }))
  })
  const melds = [
    { from: 3, pai: '5s', kakan: '5sr', consumed: ['5s', '5s', '5s'] },
    { from: 3, pai: '5mr', kakan: '5m', consumed: ['5m', '5m', '5mr'] },
    { from: 1, pai: '5p', kakan: '5pr', consumed: ['5p', '5p', '5p'] },
    { from: 0, pai: '1m', kakan: '1m', consumed: ['1m', '1m', '1m'] },
  ].map((meld, actor) => ({ ...meld, actor, type: 'kakan' }))

  async function show(stage, visibleHands) {
    await page.evaluate(({ baseline, melds, stage, visibleHands }) => {
      const { vm } = window.analysisCheck
      const north = melds[2]
      const pon = { type: 'pon', actor: north.actor, from: north.from, pai: north.pai, consumed: ['5p', '5p'] }
      const added = { type: 'kakan', actor: north.actor, pai: north.kakan, consumed: north.consumed }
      const legacy = { ...added, from: north.from }
      vm.status.visibleHands = visibleHands
      vm.gameView.table = {
        ...baseline.table,
        hands: Array.from({ length: 4 }, () => ['1s', '2s', '3s', '4s', '6p', '7p', '8p', '9p', '2m', '3m']),
        melds: melds.map(meld => [meld.actor !== north.actor || stage === 'settled' ? meld : stage === 'pending' ? pon : legacy]),
        pendingKan: stage === 'pending' ? { ...added, source: 'kakan' } : null,
        actionHistory: stage === 'legacy' ? [pon, added] : [],
      }
    }, { baseline, melds, stage, visibleHands })
  }

  async function checkGeometry(seat, direction) {
    const stack = page.locator(`.hand-calls-p${seat} .kakan-stack`)
    await stack.waitFor({ state: 'visible' })
    const geometry = await stack.evaluate(image => {
      const base = image.previousElementSibling
      const a = image.getBoundingClientRect(), b = base.getBoundingClientRect()
      const x = (a.left + a.right) / 2, y = (a.top + a.bottom) / 2
      return { dx: a.left - b.left, dy: a.top - b.top, w: b.width, h: b.height,
        count: image.closest('[class*="hand-calls-p"]').querySelectorAll('img').length,
        onTop: document.elementFromPoint(x, y) === image }
    })
    const [x, y] = direction
    const distance = x ? geometry.w : geometry.h
    assert.ok(Math.abs(geometry.dx - x * distance) < 1 && Math.abs(geometry.dy - y * distance) < 1,
      `seat ${seat} must stack one tile toward the center: ${JSON.stringify(geometry)}`)
    assert.equal(geometry.count, 4)
    assert.equal(geometry.onTop, true, `seat ${seat} stack must be visible and hit-testable`)
    const label = tile => tile.endsWith('r') ? `红${tile.slice(0, -1)}` : tile
    assert.equal(await stack.getAttribute('alt'), label(melds[seat].kakan))
    assert.equal(await stack.locator('xpath=preceding-sibling::img').getAttribute('alt'), label(melds[seat].pai))
  }

  try {
    await show('settled', false)
    for (const [seat, direction] of [[2, [0, 1]], [1, [-1, 0]], [3, [1, 0]], [0, [0, -1]]]) {
      await checkGeometry(seat, direction)
    }
    await show('pending', true)
    await checkGeometry(2, [0, 1])
    await show('legacy', true)
    await checkGeometry(2, [0, 1])
    for (const redIndex of [-1, 0, 1, 2, 3]) {
      await page.evaluate(redIndex => {
        const consumed = Array.from({ length: 4 }, (_, i) => i === redIndex ? '5pr' : '5p')
        const { gameView } = window.analysisCheck.vm
        const melds = [...gameView.table.melds]
        melds[2] = [{ type: 'ankan', actor: 2, consumed }]
        gameView.table = { ...gameView.table, melds }
      }, redIndex)
      const faces = await page.locator('.hand-calls-p2 img').evaluateAll(images =>
        images.map(image => image.getAttribute('src')))
      assert.equal(faces.length, 4)
      assert.equal(faces[0], faces[3])
      assert.ok(!faces.slice(1, 3).includes(faces[0]))
      assert.equal(faces[1] === faces[2], redIndex < 0, 'only an actual red five changes one visible face')
    }
  } finally {
    await page.evaluate(baseline => {
      const { vm } = window.analysisCheck
      vm.gameView.table = baseline.table
      vm.status.visibleHands = baseline.visibleHands
    }, baseline)
  }
}
