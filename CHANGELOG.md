# Changelog

This project follows Semantic Versioning. Versions below `1.0.0` may include
incompatible changes.

## [Unreleased]

## [1.0.0-dev.3] - 2026-12-29

<div lang="zh-CN">

### 中文

- 修复对局模式下 AI 对手可能无法正确执行吃、碰、杠、荣和等操作的问题。
- 修复部分情况下摸牌、手切、摸切和立直宣言的记录错误。
- 修复立直后暗杠、九种九牌流局及部分和牌结算错误。
- 修复加杠牌张的显示问题，以及部分涉及赤宝牌、杠宝牌的计算和牌谱导出错误。
- 修复差异阈值设为 100% 时，首选动作也被错误标记的问题。
- 牌桌现在会尽可能保持在整个窗口的水平中央，移除牌桌位置设置。
- 加快旧版牌谱存档的转换与保存，改善内置示例牌谱的打开和保存体验。

</div>

<div lang="ja-JP">

### 日本語

- 対局モードで AI の対戦相手がチー、ポン、カン、ロンなどを正しく行えないことがある不具合を修正しました。
- ツモ、手出し、ツモ切り、リーチ宣言が正しく記録されないことがある不具合を修正しました。
- リーチ後の暗槓、九種九牌による流局、一部の和了時の点数精算に関する不具合を修正しました。
- 加槓牌の表示のほか、赤ドラや槓ドラに関する点数計算や牌譜のエクスポートの不具合を修正しました。
- 「差分のしきい値」を 100% に設定すると、第一候補を選んでも誤りとして表示される不具合を修正しました。
- 牌卓をできる限りウィンドウ全体の左右中央に配置するようにし、牌卓の位置設定を削除しました。
- 旧形式の牌譜ファイルの変換と保存を高速化し、付属のサンプル牌譜を開く際や保存する際の待ち時間を短縮しました。

</div>

<div lang="en-US">

### English

- Fix an issue that could prevent AI opponents from calling chi, pon, kan, or ron correctly in Play Mode.
- Fix cases where draws, tedashi, tsumogiri, and riichi declarations were recorded incorrectly.
- Fix issues with concealed kans after riichi, abortive draws for nine terminals and honors, and score settlement for some winning hands.
- Fix the display of added kan tiles and correct scoring and record export errors involving red dora and kan dora.
- Fix an issue that flagged even the top recommendation as a mistake when the difference threshold was set to 100%.
- Keep the table as close as possible to the horizontal center of the window and remove the table position setting.
- Speed up conversion and saving of older record files and reduce the time it takes to open and save the bundled example.

</div>

## [1.0.0-dev.2] - 2026-10-31

<div lang="zh-CN">

### 中文

- 优化牌谱存储与读取，减小存档体积，改善打开、保存与恢复体验。
- 为打开、导入、保存和关闭牌谱提供统一的操作反馈。
- 支持导入本地 MJAI 和天凤 JSON 牌谱，包括 gzip 压缩文件。可在牌桌上编辑四家的玩家备注。
- 改善滚轮浏览、牌张移动和分析图表的动画表现。
- 改进分析图表的分布、刻度、图例与悬浮信息。
- 枚数预测增加理论基准。
- 调整引擎管理界面，并加快引擎设置的读取。
- 增加分析读取缓存容量设置，完善系统内存、程序内存及缓存使用情况的详情展示。
- 更新 Electron 至 43.8.4、内置 Node.js 至 24.22.1，包含相关安全修复。
- 修复多项影响牌谱浏览、对局和分析的错误。

</div>

<div lang="ja-JP">

### 日本語

- 牌譜の保存・読み込みを最適化し、ファイルサイズを縮小しました。牌譜を開く、保存する、復元する際の使い勝手も改善しました。
- 牌譜を開く、インポートする、保存する、閉じる際の処理状況の表示を統一しました。
- ローカルの MJAI および天鳳 JSON 牌譜のインポートに対応しました。gzip 圧縮ファイルも読み込めます。牌卓上で各プレイヤーのメモを編集できます。
- マウスホイールによる牌譜の閲覧、牌の移動、解析グラフのアニメーションを改善しました。
- 解析グラフの分布表示、目盛り、凡例、ホバー時の詳細表示を改善しました。
- 枚数予測に理論値との比較機能を追加しました。
- エンジン管理画面を調整し、エンジン設定の読み込みを高速化しました。
- 解析読み込みキャッシュの容量設定を追加し、システムメモリ、アプリの使用メモリ、キャッシュ使用状況の詳細表示を改善しました。
- Electron を 43.8.4、内蔵 Node.js を 24.22.1 に更新し、関連するセキュリティ修正を取り込みました。
- 牌譜の閲覧、対局、解析に影響する複数の不具合を修正しました。

</div>

<div lang="en-US">

### English

- Optimize record storage and loading, reduce file sizes, and improve opening, saving, and recovery.
- Provide consistent feedback when opening, importing, saving, and closing records.
- Support importing local MJAI and Tenhou JSON records, including gzip-compressed files. Player notes for all four seats can be edited on the table.
- Improve mouse-wheel navigation, tile movement, and analysis chart animations.
- Improve distribution displays, scales, legends, and hover details in analysis charts.
- Add a theoretical baseline to tile count predictions.
- Refine engine management and speed up loading engine settings.
- Add an analysis read-cache capacity setting and improve the details shown for system memory, application memory, and cache usage.
- Update Electron to 43.8.4 and its embedded Node.js to 24.22.1, including related security fixes.
- Fix various issues affecting record browsing, play, and analysis.

</div>

## [1.0.0-dev.1] - 2026-09-16

<div lang="zh-CN">

### 中文

- 支持立直麻将引擎协议 2.2，可显示对手向听、手牌构成、宝牌量和打点，牌张铳率、对手与牌山枚数，以及本局走向、本局收支、终局顺位和终局点数。
- 分析与控制台改为可停靠板块，可以独立显示、隐藏、拖动和调整大小，布局会自动保存。
- 重新设计分析结果的图表和悬浮信息。枚数预测可以按来源或按牌张排列，图表会随板块大小自动调整。
- 存档格式改为 `.mjstudio`，仍可打开旧 `.mjtrain` 存档。
- 界面支持简体中文、日文和英文，可以在设置中切换；默认跟随系统语言。

</div>

<div lang="ja-JP">

### 日本語

- リーチ麻雀エンジンプロトコル 2.2 に対応しました。対戦相手のシャンテン数、手牌構成、ドラ枚数、打点、牌ごとの放銃率、対戦相手と牌山の残り枚数、局の展開と収支、終局時の順位と点数を表示できます。
- 解析パネルとコンソールを自由に配置できるようになりました。パネルごとに表示、非表示、移動、サイズ変更ができ、レイアウトは自動で保存されます。
- 解析結果のグラフと詳細表示を刷新しました。枚数予測は予測元別または牌別に並べられ、パネルの大きさに合わせて表示が調整されます。
- 牌譜の保存形式を `.mjstudio` に変更しました。旧 `.mjtrain` 形式のファイルも引き続き開けます。
- 中国語（簡体字）、日本語、英語の表示に対応しました。設定から切り替えられ、初期設定ではシステムの言語に合わせます。

</div>

<div lang="en-US">

### English

- Add support for Riichi Engine Protocol 2.2, including opponent shanten, concealed tiles, dora and hand value; tile deal-in probabilities; opponent and wall tile counts; round outcomes and score changes; and final placements and scores.
- Make the analysis panels and console dockable. Each panel can be shown, hidden, moved, and resized independently, and the layout is saved automatically.
- Redesign the analysis charts and hover details. Tile count predictions can be arranged by source or by tile, and charts adapt to the available panel size.
- Change the record format to `.mjstudio`. Legacy `.mjtrain` records can still be opened.
- Add Simplified Chinese, Japanese, and English interface languages. The app follows the system language by default and can be changed in Settings.

</div>

## [0.4.0] - 2026-08-15

<div lang="zh-CN">

### 中文

- 支持对局练习和牌谱研究，可以回看牌局、建立分支并为节点添加评注。
- 支持打开和保存 `.mjtrain` 存档，以及导入 Mortal 在线分析和天凤自定义牌谱。导入后可以重建未知牌山并进入对局模式。
- 兼容立直麻将引擎协议 v2。可以分别选择每项输出使用的引擎，同一引擎也可以同时提供多项输出。
- 支持动作推荐、对手向听预测和牌张铳率预测。评估表可以显示指标名称和引擎提供的附加数据。
- 可以根据输出能力筛选引擎，分别加载或卸载已配置的引擎，并在下次启动时恢复此前的加载状态。
- 支持安装和选择外部音效包。
- 改进跳过鸣牌和其他响应选择在牌局分支与分析结果中的显示。
- 增加牌桌位置设置，并改进引擎管理、设置界面和程序状态显示。
- 改进未保存牌谱的恢复；如果关闭程序时仍有未保存的修改，下次启动时可以从关闭的位置继续。
- 重写使用和开发文档，提供中文、日文和英文版本。发布包附带主程序许可证和第三方许可文件。

</div>

<div lang="ja-JP">

### 日本語

- 対局練習と牌譜検討に対応し、対局の振り返り、分岐の作成、ノードへのコメント記録ができます。
- `.mjtrain` 形式の牌譜を開いて保存できるほか、Mortal オンライン解析と天鳳カスタム牌譜をインポートできます。インポート後は、未確定部分の牌山を再構築して対局モードへ移ることもできます。
- リーチ麻雀エンジンプロトコル v2 に対応しました。出力ごとに使用するエンジンを選択でき、1 つのエンジンに複数の出力を割り当てることもできます。
- 行動選択、対戦相手のシャンテン状態、牌ごとの放銃率を解析できます。評価表には、指標名とエンジンが提供する追加データも表示されます。
- 対応する出力でエンジンを絞り込み、設定済みのエンジンを個別に読み込みまたは解除できます。終了時に読み込まれていたエンジンは、次回起動時に復元されます。
- 外部効果音パックを導入して選択できます。
- 鳴きを見送った場面やその他の応答選択について、牌譜の分岐と解析結果での表示を改善しました。
- 牌卓の位置設定を追加し、エンジン管理、設定画面、アプリケーションの状態表示を改善しました。
- 未保存の牌譜を復元できるよう改善しました。変更を保存せずに終了した場合は、次回起動時に終了した位置から再開できます。
- 利用者向けおよび開発者向けドキュメントを書き直し、中国語、日本語、英語で提供します。配布パッケージには、本体のライセンスと第三者ライセンスの文書も収録しています。

</div>

<div lang="en-US">

### English

- Add play and research workflows for reviewing games, creating branches, and recording comments on individual nodes.
- Open and save `.mjtrain` records, and import Mortal online analysis and Tenhou custom game records. Unknown walls can be reconstructed after import so that the game can be continued in play mode.
- Add support for Riichi Engine Protocol v2. Users can assign an engine to each output separately or use one engine for multiple outputs.
- Support action recommendations, opponent shanten predictions, and tile-specific deal-in probability predictions. The evaluation table also shows metric names and additional data supplied by engines.
- Filter engines by their available outputs and load or unload each configured engine independently. Engines that were loaded when the application closed are restored on the next launch.
- Install and select external sound packs.
- Improve how skipped calls and other reaction choices appear in game branches and analysis results.
- Add table-position settings and improve engine management, application settings, and status information.
- Improve recovery of unsaved records. If the application closes with unsaved changes, the next session can continue from the same position.
- Rewrite the user and development documentation in Chinese, Japanese, and English. Release packages include the application license and third-party license files.

</div>

## [0.4.0-alpha.3] - 2026-08-12

<div lang="zh-CN">

### 中文

- 兼容立直麻将引擎协议 v2 草案。一个引擎可以提供多种分析结果，用户可以分别选择每项受支持的结果由哪个引擎提供。
- 可以根据引擎提供的结果筛选和选择引擎，并分别加载或卸载各个已配置的引擎。
- 评估表现在会显示指标名称，以及引擎提供的附加数据。
- 牌桌位置可以选择靠左、居中或靠右，并保持一致的边距。
- 改进对跳过鸣牌和其他响应选择的处理与分析。
- 下次启动时恢复程序关闭前仍处于加载状态的引擎。
- 在状态栏显示程序内存和系统可用内存。
- 改进关闭程序时对未保存牌谱的恢复。

</div>

<div lang="ja-JP">

### 日本語

- リーチ麻雀エンジンプロトコル v2 ドラフトに対応しました。1つのエンジンから複数種類の分析結果を受け取り、対応する結果ごとに使用するエンジンを選べます。
- エンジンが提供する結果で絞り込み、設定済みの各エンジンを個別にロードまたはアンロードできます。
- 評価表に指標名とエンジンが提供する追加データを表示します。
- 牌卓の位置を左、中央、右から選択でき、端との間隔も統一しました。
- 鳴きを見送った場面やその他の応答選択の処理と分析を改善しました。
- 終了時にロードされていたエンジンを次回起動時に復元します。
- ステータスバーにアプリの使用メモリとシステムの空きメモリを表示します。
- アプリ終了時の未保存牌譜の復元を改善しました。

</div>

<div lang="en-US">

### English

- Add support for the Riichi Engine Protocol v2 draft. Engines may provide
  several kinds of analysis, and users can choose which engine supplies each
  supported result.
- Make it easier to filter and select engines by the results they provide, and
  load or unload each configured engine independently.
- Improve the decision evaluation table to show metric names and additional
  data provided by engines.
- Add left, center, and right table-position options with consistent edge
  spacing.
- Improve the handling and analysis of skipped calls and other reaction choices.
- Restore engines that were loaded when the application was last closed.
- Show application memory and available system memory in the status bar.
- Improve recovery of unsaved records when closing the application.

</div>

## [0.4.0-alpha.2] - 2026-08-05

- Add discovery and configuration of external engine and model packages through
  Riichi Engine Protocol.
- Add discoverable sound packs and sound-pack selection in the application
  settings.
- Improve game-record importing, wall reconstruction, branching, and storage
  efficiency.
- Improve the unloaded state, application title, settings layout, and licensing
  information shown in the application.
- Rewrite the project documentation in multiple languages, and add reproducible
  local development, testing, debugging, and Windows build workflows.
- Include the application license and third-party attribution in packaged
  application resources.

## [0.4.0-alpha.1] - 2026-08-02

- Initial development release.
- Add branching game records, decision analysis, opponent analysis, and engine
  package management.
- Add external game-record import and export.
