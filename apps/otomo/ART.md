# むかいの席（アプリ）の絵と音の出どころ

決まりはプロジェクトの claude/game-art-rule.md。ゲームのリポジトリは juice0402/otomo-game（音の出どころは docs/sounds.md・絵の作り方は docs/recipe.md と docs/art-pipeline.md）。

| もの | 出どころ | アプリに入れる |
| --- | --- | --- |
| アイコン | Codex で描き下ろした絵（art-irai #806 の依頼書 → #807・マグと湯気を少し大きく切りだした C・2026-12-11）。ゲームの docs/kobo/icon.png（1024×1024） | icon.png |
| 部屋・人・服・表情・季節と天気の窓 | Codex で描き下ろした絵（art-irai の requests/otomo/） | Game/assets |
| 光・時間の色・雨と雪・雷の光・湯気・花びら・画面の部品・ロゴ | コードで描く（C） | Game/index.html・assets |
| 環境音・生活音（雨音・鳥・虫・鈴など） | コードで作った音（Web Audio・C） | なし（その場で作る） |
| BGM | 曲はコード（C）。楽器の音は Salamander Grand Piano（Alexander Holm・CC BY 3.0）と FluidR3_GM（Frank Wen・MIT）。クレジットはゲームの設定のいちばん下 | Game/assets |
| 字 | Shippori Mincho・EB Garamond（SIL OFL 1.1）。ゲームが同梱 | Game/assets |

- Canva のライブラリの素材と Canva の音楽は使わない
- 実在の人・作品・会社の名前や印、ほかの人のキャラクターは使っていない
- 生成 AI はアプリの中で呼ばない（絵は作ってから入れるだけ）
