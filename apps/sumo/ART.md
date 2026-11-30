# 紙一重（アプリ）の絵と音の出どころ

決まりはプロジェクトの claude/game-art-rule.md（sumo の例外もそこ）。ゲームのリポジトリは juice0402/sumo-game（音の出どころは docs/sounds.md）。

| もの | 出どころ | アプリに入れる |
| --- | --- | --- |
| アイコン | Codex で描き下ろした絵（art-irai の app-icon・まわしの色はコードで朱に・2026-11-30）。ゲームの docs/kobo/icon.png（1024×1024） | icon.png |
| Game Center の実績のバッジ | Codex で描き下ろした判子の切り絵（art-irai の gc-badge・字なし）。ゲームの docs/kobo/achievements/ | App Store Connect（asc.py） |
| 福箱まわり・本場所の会場の部品・特殊土俵・取組の筆のエフェクト | Codex で描き下ろした絵（game-art-rule.md の sumo の例外） | Game/assets |
| 力士・土俵・画面の部品 | コードで描く（C） | Game/index.html・assets |
| 曲（BGM） | Lyria（Gemini API・koe-irai で作った・2026-11-30） | Game/assets |
| 効果音 | koe-irai の sfx（CC0 など・出どころはゲームの docs/sounds.md） | Game/assets |
| 字 | Yuji Syuku・Zen Kaku Gothic New（SIL OFL 1.1）。ゲームが同梱 | Game/assets |

- Canva のライブラリの素材と Canva の音楽は使わない
- 実在の力士・団体の名前や印、ほかの人のキャラクターは使っていない
- 曲は Lyria で作った音のファイルを入れるだけ（アプリは Gemini API を呼ばない）。Gemini API Additional Terms of Service は 2026-11-30 に読み直し（Effective March 23, 2026・11/24 と同じ）
