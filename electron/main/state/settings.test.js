const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')

const {
  buildPortableDefaultSettings,
  buildSettings,
  loadSettings,
  migrateSettings,
  normalizeTrainingMode,
  saveSettings,
} = require('./settings')
const { createDefaultDockLayout } = require('./workspace-layout')

function expectedWorkspaceLayout({ legacyOrder, ...overrides } = {}) {
  const firstRun = legacyOrder === undefined
  return {
    layout: createDefaultDockLayout(legacyOrder),
    analysisVisible: firstRun,
    analysisPanels: {
      opponents: true,
      game: true,
      risk: firstRun,
      counts: firstRun,
    },
    consoleVisible: true,
    panelSizeFractionsVersion: 2,
    panelSizeFractions: firstRun ? {
      console: { horizontal: 0.185, vertical: 0.32 },
      'analysis-opponents': { horizontal: 0.212, vertical: 0.32 },
      'analysis-game': { horizontal: 0.254, vertical: 0.32 },
      'analysis-risk': { horizontal: 0.167, vertical: 0.32 },
      'analysis-counts': { horizontal: 0.29, vertical: 0.32 },
    } : {},
    ...overrides,
  }
}

function testPortableDefaultsHaveNoEngines() {
  const settings = buildPortableDefaultSettings()
  assert.deepEqual(settings.engines.profiles, [])
  assert.deepEqual(settings.engines.loadedProfileIds, [])
  assert.equal(settings.engines.outputAssignments['action-recommendation'], '')
  assert.equal(settings.audio.volume, 50)
  assert.equal(settings.audio.soundPackId, '')
  assert.equal('tablePosition' in settings.display, false)
  assert.equal(settings.display.language, 'system')
  assert.deepEqual(settings.display.workspaceLayout, expectedWorkspaceLayout())
  assert.equal('voice' in settings.audio, false)
}

function testCurrentConfigPathTakesPriorityAndLegacyNameRemainsCompatible() {
  const settings = buildPortableDefaultSettings()
  assert.equal(
    buildSettings(settings, {
      env: { RMS_BACKEND_CONFIG: 'current.json', MJAI_TRAINER_CONFIG: 'legacy.json' },
    }).configPath,
    'current.json',
  )
  assert.equal(
    buildSettings(settings, { env: { MJAI_TRAINER_CONFIG: 'legacy.json' } }).configPath,
    'legacy.json',
  )
}

function testTrainingModesUseCurrentValuesAndMigrateLegacyNames() {
  const expectations = {
    no_review: 'no_review',
    preview_before_click: 'preview_before_click',
    threshold_review: 'threshold_review',
    always_review: 'always_review',
    free_play: 'preview_before_click',
    guided: 'threshold_review',
    strict: 'always_review',
    unknown: 'threshold_review',
  }
  for (const [value, expected] of Object.entries(expectations)) {
    assert.equal(normalizeTrainingMode(value), expected)
  }
  assert.equal(normalizeTrainingMode(undefined), 'threshold_review')
}

function testUserProfilePersists() {
  const portableDir = fs.mkdtempSync(path.join(os.tmpdir(), 'riichi-studio-settings-'))
  const options = { appDir: portableDir, portableDir, resourceDir: portableDir }
  try {
    const settings = loadSettings(options)
    settings.engines.profiles.push({
      id: 'profile.example',
      name: 'My engine',
      engineId: 'example.engine',
      enginePath: 'C:\\engine\\engine.exe',
      weights: [{ slotId: 'model', format: 'example', path: 'C:\\engine\\model.bin' }],
      device: 'cpu',
      options: { temperature: 0.5 },
    })
    settings.engines.outputAssignments['action-recommendation'] = 'profile.example'
    settings.engines.loadedProfileIds = ['profile.example']
    settings.display.language = 'ja-JP'
    settings.display.workspaceLayout = {
      layout: createDefaultDockLayout(['console', 'table', 'analysis']),
      analysisVisible: true,
      analysisPanels: {
        opponents: true,
        game: false,
        risk: true,
        counts: false,
      },
      consoleVisible: false,
      panelSizeFractionsVersion: 2,
      panelSizeFractions: {
        console: { horizontal: 0.19, vertical: 0.31 },
        'analysis-game': { horizontal: 0.24 },
      },
    }
    saveSettings(settings, options)
    const reloaded = loadSettings(options)
    assert.equal(reloaded.engines.outputAssignments['action-recommendation'], 'profile.example')
    assert.equal(reloaded.engines.profiles[0].name, 'My engine')
    assert.deepEqual(reloaded.engines.loadedProfileIds, ['profile.example'])
    assert.equal(reloaded.display.language, 'ja-JP')
    assert.deepEqual(reloaded.display.workspaceLayout, {
      layout: createDefaultDockLayout(['console', 'table', 'analysis']),
      analysisVisible: true,
      analysisPanels: {
        opponents: true,
        game: false,
        risk: true,
        counts: false,
      },
      consoleVisible: false,
      panelSizeFractionsVersion: 2,
      panelSizeFractions: {
        console: { horizontal: 0.19, vertical: 0.31 },
        'analysis-game': { horizontal: 0.24 },
      },
    })
  } finally {
    fs.rmSync(portableDir, { recursive: true, force: true })
  }
}

function testLegacyTablePositionIsRetiredWithoutChangingOtherSettings() {
  const portableDir = fs.mkdtempSync(path.join(os.tmpdir(), 'riichi-studio-display-settings-'))
  const options = { appDir: portableDir, portableDir, resourceDir: portableDir }
  try {
    const config = path.join(portableDir, 'config.json')
    fs.writeFileSync(config, JSON.stringify({
      display: { tablePosition: 'right', uiScale: 1.25, colorScheme: 'naga' },
    }))
    const migrated = migrateSettings(options)
    assert.equal('tablePosition' in migrated.display, false)
    assert.equal('tablePosition' in JSON.parse(fs.readFileSync(config, 'utf8')).display, false)
    assert.equal(loadSettings(options).display.uiScale, 1.25)
    assert.equal(loadSettings(options).display.colorScheme, 'naga')
  } finally {
    fs.rmSync(portableDir, { recursive: true, force: true })
  }
}

function testNagaColorSchemePersists() {
  const portableDir = fs.mkdtempSync(path.join(os.tmpdir(), 'riichi-studio-color-scheme-settings-'))
  const options = { appDir: portableDir, portableDir, resourceDir: portableDir }
  try {
    fs.writeFileSync(path.join(portableDir, 'config.json'), JSON.stringify({
      display: { colorScheme: 'naga' },
    }))
    assert.equal(loadSettings(options).display.colorScheme, 'naga')
  } finally {
    fs.rmSync(portableDir, { recursive: true, force: true })
  }
}

function testInvalidLanguageUsesSystem() {
  const portableDir = fs.mkdtempSync(path.join(os.tmpdir(), 'riichi-studio-language-settings-'))
  const options = { appDir: portableDir, portableDir, resourceDir: portableDir }
  try {
    fs.writeFileSync(path.join(portableDir, 'config.json'), JSON.stringify({
      display: { language: 'fr-FR' },
    }))
    assert.equal(loadSettings(options).display.language, 'system')
  } finally {
    fs.rmSync(portableDir, { recursive: true, force: true })
  }
}

function testInvalidWorkspaceLayoutUsesSafeDefaults() {
  const portableDir = fs.mkdtempSync(path.join(os.tmpdir(), 'riichi-studio-workspace-settings-'))
  const options = { appDir: portableDir, portableDir, resourceDir: portableDir }
  try {
    fs.writeFileSync(path.join(portableDir, 'config.json'), JSON.stringify({
      display: {
        workspaceLayout: {
          order: ['console', 'unknown', 'console'],
          analysisVisible: 'yes',
          consoleVisible: 'no',
          panelSizeFractions: {
            console: { horizontal: 2, vertical: 0.03 },
            'analysis-game': { horizontal: 0.9, vertical: '0.4' },
            unknown: { horizontal: 0.5 },
          },
        },
      },
    }))
    assert.deepEqual(
      loadSettings(options).display.workspaceLayout,
      expectedWorkspaceLayout({
        legacyOrder: ['console', 'table', 'analysis'],
        panelSizeFractions: {},
      }),
    )
  } finally {
    fs.rmSync(portableDir, { recursive: true, force: true })
  }
}

function testSoundPackSelectionPersistsOnlyWhileAvailable() {
  const portableDir = fs.mkdtempSync(path.join(os.tmpdir(), 'riichi-studio-sound-settings-'))
  const options = { appDir: portableDir, portableDir, resourceDir: portableDir }
  const packageRoot = path.join(portableDir, '.mjai-runtime', 'sound-packs', 'test')
  const manifestPath = path.join(packageRoot, 'test.soundpack.json')
  const soundPath = path.join(packageRoot, 'sounds', 'discard.wav')
  try {
    fs.mkdirSync(path.dirname(soundPath), { recursive: true })
    fs.writeFileSync(soundPath, 'test')
    fs.writeFileSync(manifestPath, JSON.stringify({
      schemaVersion: 1,
      id: 'local.test.sound',
      name: 'Test Sound',
      version: '1.0.0',
      sounds: { 'tile.discard': 'sounds/discard.wav' },
    }))
    const settings = loadSettings(options)
    settings.audio.soundPackId = 'local.test.sound'
    saveSettings(settings, options)
    assert.equal(loadSettings(options).audio.soundPackId, 'local.test.sound')
    fs.rmSync(manifestPath)
    assert.equal(loadSettings(options).audio.soundPackId, '')
  } finally {
    fs.rmSync(portableDir, { recursive: true, force: true })
  }
}

testPortableDefaultsHaveNoEngines()
testCurrentConfigPathTakesPriorityAndLegacyNameRemainsCompatible()
testTrainingModesUseCurrentValuesAndMigrateLegacyNames()
testUserProfilePersists()
testSoundPackSelectionPersistsOnlyWhileAvailable()
testLegacyTablePositionIsRetiredWithoutChangingOtherSettings()
testNagaColorSchemePersists()
testInvalidLanguageUsesSystem()
testInvalidWorkspaceLayoutUsesSafeDefaults()
console.log('settings tests passed')
