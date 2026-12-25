# ペンギンリロール（アプリ）の絵と音の出どころ

決まりはプロジェクトの claude/game-art-rule.md。ゲームのリポジトリは juice0402/world-reroll（音の出どころは docs/sounds.md・アプリに入れるのは枝 release のまとめた版＝index.html と assets/）。

| もの | 出どころ | アプリに入れる |
| --- | --- | --- |
| アイコン | コードで作った絵（C・ゲームの模型を撮った物。ゲームの `python3 tools/kobo.py --icon` → docs/kobo/icon.png・1024×1024・字なし） | icon.png |
| ペンギン・敵・世界・武器・エフェクト・画面の部品 | コードで描く（C・箱を積んだボクセル・その場で作る） | Game/index.html・assets |
| 装備や素材の小さな絵（assets/icons/*.webp） | コードで作った絵（C・ゲームの模型を小さく撮った物） | Game/assets |
| 曲（BGM・assets/bgm/） | Lyria（Gemini API・koe-irai で作った・2026-12-21〜22。一覧はゲームの docs/sounds.md） | Game/assets |
| 効果音 | コードで作った音（Web Audio・C） | なし（その場で作る） |
| 3D の部品 | three.js（MIT License・ライセンスの文は assets/three.LICENSE）。ゲームが同梱 | Game/assets |
| 字 | 端末の字（同梱のフォントなし） | なし |

- 外の画像・Canva の素材と音楽は使わない
- 実在の人・作品・会社の名前や印、ほかの人のキャラクターは使っていない
- 曲は Lyria で作った音のファイルを入れるだけ（アプリは Gemini API を呼ばない）。「人が演奏した」と書かない。Gemini API Additional Terms of Service は 2026-12-25 に読み直し（Effective March 23, 2026・11/30 と同じ）
- 生成 AI はアプリの中で呼ばない
