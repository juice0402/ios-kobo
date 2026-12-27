# ギスるバトル（アプリ）の絵と音の出どころ

決まりはプロジェクトの claude/game-art-rule.md。ゲームのリポジトリは juice0402/kakiate（一覧はゲームの docs/ART.md と src/data/media.js・アプリに入れるのは index.html 1つ）。

| もの | 出どころ | アプリに入れる |
| --- | --- | --- |
| アイコン | Codex の絵（A・ねりもんの はんぺん・ゲームの docs/kobo/app-icon.png・1024×1024） | icon.png |
| はんぺんの絵（タイトル・遊びの札） | Codex の絵（A・2026-12-25・依頼書は art-irai の requests/kakiate/） | Game/index.html |
| 対戦の画面・幕・ロゴ・画面の部品 | コードで描く（C・canvas・CSS・SVG） | Game/index.html |
| 効果音 | コードで作った音（C・その場で作る） | なし |
| 曲（3つ） | 自分のスクリプトで作曲し、FluidR3_GM のサウンドフォント（MIT License）で音にした物（C） | Game/index.html |
| スクショ | アプリと同じ画面を headless Chrome で撮った物（scripts/shots.py） | なし（お店の絵） |
