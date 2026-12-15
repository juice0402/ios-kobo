# ぺたぺたアイランド（アプリ）の絵と音の出どころ

決まりはプロジェクトの claude/game-art-rule.md。ゲームのリポジトリは juice0402/penguin-island（音の一覧は docs/SOUNDS.md）。

| もの | 出どころ | アプリに入れる |
| --- | --- | --- |
| アイコン | コードで作った絵（C・ゲームのボクセルの模型を tools/kobo/art.js で撮った・docs/kobo/icon.png・1024×1024） | icon.png |
| 島・ペンギン・建物・かざり・きせかえ・画面の部品 | コードで作るボクセルの模型と描画（C・その場で作る） | Game/engine・game |
| Game Center のバッジ | コードで作った絵（C・tools/kobo/art.js → docs/kobo/achievements/） | App Store Connect（アプリの中には入れない） |
| BGM 2曲・ジングル2つ | 曲はコード（C）。楽器の音は FluidR3_GM（Frank Wen・MIT） | Game/assets/snd |
| 効果音 | Kenney Interface Sounds・Wyzowl SFX Kit（どちらも CC0）とコードの音 | Game/assets/snd |
| 3D の描画 | three.js（MIT・ライセンスの文は assets/three.LICENSE）。ゲームが同梱 | Game/assets |
| 字 | 端末の字（同梱しない） | なし |

- クレジットはゲームの「せってい」の札の下
- Canva のライブラリの素材と Canva の音楽は使わない
- 実在の人・作品・会社の名前や印、ほかの人のキャラクターは使っていない。お店の文にほかの作品の名前や「〇〇風」は書かない
- 生成 AI はアプリの中で呼ばない
