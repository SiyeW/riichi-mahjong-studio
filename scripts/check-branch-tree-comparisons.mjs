import assert from 'node:assert/strict'

export async function checkBranchTreeComparisons(page) {
  await page.evaluate(() => {
    const { vm } = window.analysisCheck
    window.analysisCheck.branchColorBaseline = {
      tree: vm.gameView.tree,
      threshold: vm.settings.training.mistakeThreshold,
    }
    const ids = ['root', 'best', 'best-without-probability', 'equal', 'second', 'at-threshold', 'unscored', 'opponent']
    vm.settings.training.mistakeThreshold = 1
    vm.gameView.tree = {
      currentRoundRootId: ids[0],
      nodes: ids.map((id, depth) => {
        const actor = id === 'opponent' ? 1 : 0
        return {
          id, depth, parentId: ids[depth - 1] ?? null,
          children: ids[depth + 1] ? [ids[depth + 1]] : [],
          mainChildId: ids[depth + 1] ?? null,
          type: depth ? 'action' : 'root', isDecision: depth > 0,
          action: depth ? { type: 'dahai', actor, pai: '1m' } : null,
          comparison: !depth || id === 'unscored' ? null : {
            actor, isBest: depth <= 2, bestProbability: 0.8,
            chosenProbability: [null, 0.8, null, 0.8, 0.4, 0.2, null, 0.8][depth],
          },
        }
      }),
    }
  })
  try {
    const dots = page.locator('.tree-scroll-svg circle.tree-dot')
    await dots.nth(6).waitFor({ state: 'attached' })
    const fills = () => dots.evaluateAll(elements => elements.map(element => element.getAttribute('fill')))
    const green = 'hsl(120, 70%, 45%)'
    const neutral = ['hsl(188, 35%, 44%)', 'hsl(184, 8%, 46%)']
    assert.deepEqual(await fills(), [
      green, green, green, 'hsl(30, 75%, 48%)', 'hsl(15, 75%, 48%)', ...neutral,
    ], 'at 100% the best and equal-strength choices stay green while weaker choices keep their gradient')
    await page.evaluate(() => { window.analysisCheck.vm.settings.training.mistakeThreshold = 0.25 })
    assert.deepEqual(await fills(), [
      green, green, green, 'hsl(80, 70%, 45%)', 'hsl(60, 70%, 45%)', ...neutral,
    ], 'lowering the threshold repaints the existing dots without coloring unscored or opponent nodes')
  } finally {
    await page.evaluate(() => {
      const { vm, branchColorBaseline } = window.analysisCheck
      vm.gameView.tree = branchColorBaseline.tree
      vm.settings.training.mistakeThreshold = branchColorBaseline.threshold
      delete window.analysisCheck.branchColorBaseline
    })
  }
}
