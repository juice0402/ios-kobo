# 星屑テラリウム（アプリ）の絵と音の出どころ

決まりはプロジェクトの claude/game-art-rule.md。ゲームのリポジトリは juice0402/hoshikuzu（絵の作り方は src/view/・音は src/audio/）。

| もの | 出どころ | アプリに入れる |
| --- | --- | --- |
| アイコン | コードで描いた絵（C・ゲームの tools/icon.mjs → docs/kobo/icon.png・1024×1024・2026-12-14 の B「ガラスの中の星」） | icon.png |
| 窓の景色・星・生き物・町・コロニーの部屋・画面の部品・写すの絵 | コードで描く（C・整数ピクセルのドット絵・その場で作る） | Game/index.html・assets |
| Game Center の実績のバッジ | コードで描いた絵（C・ゲームの tools/badges.mjs → docs/kobo/achievements/） | App Store Connect（アプリの中には入れない） |
| BGM・効果音 | コードで作った音（Web Audio・C） | なし（その場で作る） |
| 字 | Stick（SIL OFL 1.1・使う字だけに小さくした物。ライセンスの文は assets/fonts/OFL-Stick.txt）。ゲームが同梱 | Game/assets |

- 外の素材・外の画像・Canva の素材と音楽は使わない
- 実在の人・作品・会社の名前や印、ほかの人のキャラクターは使っていない
- 生成 AI はアプリの中で呼ばない
