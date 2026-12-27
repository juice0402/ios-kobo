# ios-kobo

あそびトーク ゲーム工房のゲームを、iPhone・iPad のアプリにして App Store に出すしくみ。
GitHub Actions の Mac（公開リポジトリなので無料）で組み立てる。手元に Mac はいらない。

## しくみ

```
apps/<ゲーム>/app.json   名前・バンドル ID・ゲームのリポジトリと版・言語・スクショの台本
apps/<ゲーム>/icon.png   アイコン（1024px・透明なし）
apps/<ゲーム>/store/     App Store の文（ja・en-US：名前・サブタイトル・説明・キーワード・宣伝文）
apps/<ゲーム>/pages.json サポートのページの文
shell/                   全部のゲームで共通のアプリ（SwiftUI ＋ WKWebView。ゲームは同梱でネット不要）
                         ふつうは Game/index.html を file:// で開く。app.json に "origin": "scheme" があるアプリだけ
                         kobo://localhost/ で開く（GameSchemeHandler.swift。fetch で曲や声を読むゲーム用・出したあとは切りかえない）
scripts/prepare.py       ゲームを取りこみ、フォントを同梱し、オフラインの点検をして Xcode のプロジェクトを作る
scripts/pages.py         サポートとプライバシーポリシー（オンライン対戦のあるゲームは利用規約も）のページを docs/ に作る（GitHub Pages）
scripts/gamecenter.py    ゲームの docs/kobo/gamecenter.json（Game Center のランキングと実績）の点検
scripts/shots.py         App Store のスクショ（Linux の headless Chrome）
scripts/promo.py         スクショを宣伝の絵（案A）に包む・縦の宣伝動画（app.json に promo があるアプリ）
scripts/preview.py       App Store のプレビュー動画（本物の画面の録画＋テロップ。app.json に preview があるアプリ）
.github/workflows/ios.yml
.github/workflows/metrics.yml  App Store の数字を毎日集めて枝 metrics へ
```

Actions の「iOS アプリ」を手で動かすときの「すること」:

| すること | 中身 | Apple の鍵 |
| --- | --- | --- |
| check | オフラインの点検・スクショ（iPhone 6.9 インチ・iPad 13 インチ）・Mac で組み立ててシミュレーターで起動 | いらない |
| testflight | 署名して TestFlight へ | いる |
| store | ストアの文とスクショを送る（審査には出さない） | いる |
| review | 審査に出す（文とスクショは送らない。先に store で送る。deliver は文を送ると審査の添付ファイルを消すため）。まだ審査を通っていない Game Center のランキング・実績があれば、版といっしょに出す（下の「Game Center」） | いる |
| preview | プレビュー動画と縦の宣伝動画を作って成果物にするだけ（App Store Connect には送らない。Mac も使わない） | いらない |
| experiment | 宣伝の絵に包んだスクショで、公開中のページの A/B テストを作る（審査への提出と開始はしない。Mac は使わない。下の「A/B テスト」） | いる |
| attach | 枝 review-media の <app>/ の画面収録などを、直せる版の審査の添付ファイルにする（審査には出さない。Mac は使わない。下の「審査の添付ファイル」） | いる |
| promo | store/<言語>/promotional_text.txt を、公開中の版（と直せる版）のプロモーション用テキストにする（審査なし。Mac もスクショも使わない。下の「プロモーション用テキスト」） | いる |

store では、app.json に preview があるアプリはプレビュー動画も作り、文とスクショのあとに `asc.py previews` で送る（前の動画は入れかえ。fastlane deliver はプレビュー動画を送れないため App Store Connect API で）。promo があるアプリは、スクショが宣伝の絵（案A）に包まれてから送られる。

main に push したときと PR のときに、全部のゲームで check が動く。

## 数字を集める（metrics.yml・asc.py analytics）

Actions の「App Store の数字」が毎日 10:17（日本時間）に、App Store Connect の Analytics Reports API で数字を集め、データだけの枝 `metrics` の `metrics/<app>.csv` に足す（main には push しない）。国（Territory）ごとの数は `metrics/<app>-territory.csv`（列 `territory` は Apple の値のまま・空は「?」・4つとも 0 の行はなし）。対象は app.json に `storeUrl` があるアプリ。手で動かすときはアプリの名前を入れられる。

列は `date,impressions,product_page_views,first_time_downloads,redownloads`。報告は App Store Discovery and Engagement と App Store Downloads の Standard・DAILY。

| 列 | 数えるもの |
| --- | --- |
| impressions | Event が Impression |
| product_page_views | Event が Page view で、Page Type が Product page |
| first_time_downloads | Download Type が First-time Download |
| redownloads | Download Type が Redownload（アップデート・復元は数えない） |

- はじめて動かすと、そのアプリの報告（ONGOING）を頼むだけ。最初の報告は24〜48時間後
- その日の数字が決まるのは2〜3日あと。同じ日は、いちばん新しい報告の数で入れかえる（前の報告と足さない）
- 5人・5台より少ない行は Apple が消し、数字にノイズも足されるので、小さいアプリは少なめに出る
- 知らない値・足りない列・知らない報告の名前があると、勝手に数えずに止める（`asc.py` の `ANALYTICS_REPORTS` を直す）
- テストは `python3 scripts/test_asc_analytics.py`（にせの App Store Connect。ios.yml の check でも動く）

## A/B テスト（プロダクトページの最適化・asc.py experiment）

いま公開中のページのスクショを、宣伝の絵（app.json の promo。ひらがなバランスは「画用紙と机」）に包んだスクショとくらべる。スクショだけのテストは新しい版がいらない（アイコンを変えるときだけ版が要る）。プレビュー動画はテストに入れない。

1. Actions の「iOS アプリ」を、app にアプリ、すること に experiment をえらんで動かす。スクショを撮って包み、`asc.py experiment` が App Store Connect にテスト「スクショ 画用紙と机」を作る（トリートメント「画用紙と机」1つ・ja と en-US・iPhone 6.9 インチと iPad 13 インチ・半分の人に新しいスクショ）。同じ名前のテストが準備中なら、作らずに中身を入れかえる。審査中・動いている・終わったテストにはさわらない
2. App Store Connect の「アプリ」→ ひらがなバランス →「プロダクトページの最適化」で、テストを開いてスクショを見て、審査に提出する（ためす案は App Review の承認が要る）
3. 承認されたら、同じ画面で「テストを開始」。テストは一度に1つ・最長90日。iOS 15 以上の人に出る
4. 結果は App Store Connect の「アナリティクス」→「プロダクトページの最適化」で見る（インプレッション・コンバージョン率・改善率）。信頼度が90%になるまで待ってから決める。新しいスクショのほうがよければ、その画面で「トリートメントを適用」

- 割合や名前を変えるときは `python3 scripts/asc.py experiment <app> <スクショのフォルダ> --percent 30 --name 名前`（フォルダは fastlane/screenshots/<言語>/<場面>-<機種>.png の並び）
- テストは `python3 scripts/test_asc_experiment.py`（にせの App Store Connect。ios.yml の check でも動く）

## 審査の添付ファイル（App Review の画面収録・asc.py attach）
- store と review は deliver の前に `asc.py review-detail <app>` で版の「App Review に関する情報」を作っておく（新しいアプリの1回目はまだなく、deliver が審査の添付を読みにいって「No data」で止まった・11/30 紙一重）

新しいアプリの1本目は「Guideline 2.1 Information Needed」で戻ることがあるので、実機（iPad・最新の iPadOS）の画面収録を審査の添付ファイルに入れる。審査のメモ（目的・あそび方など）と連絡先は、いまも App Store Connect の画面で入れる。

1. 動画（mp4・mov。ほかに png・jpg・pdf も）を、データだけの枝 `review-media` の `<app>/` に置く（main には入れない。公開のリポジトリなので、通知や個人の情報が映っていないものだけ）。大きい動画は H.264 で小さくしてから
2. Actions の「iOS アプリ」を、app にアプリ、すること に attach をえらんで動かす。`asc.py attach` が、直せる版（app.json の version が先）の「App Review に関する情報」に添付する
3. そのあと review で審査に出す

- 順番は store → attach → review。store（fastlane deliver）は文を送るとき添付を消すので、store でも枝にファイルがあれば最後に送りなおす
- 同じ名前の添付は入れかえ、名前と大きさが同じで処理ずみなら送らない。画面で入れたほかの名前の添付はさわらない。審査中・公開中の版には添付できない（止める）
- テストは `python3 scripts/test_asc_attach.py`（にせの App Store Connect。ios.yml の check でも動く）

## プロモーション用テキスト（asc.py promo）

説明のいちばん上に出る短い文（170 文字まで）。公開中のアプリでも、審査なしでいつでも変えられる（説明・キーワード・スクショは次の版まで変えられない）。

1. `apps/<app>/store/<言語>/promotional_text.txt` を直して main に入れる
2. Actions の「iOS アプリ」を、app にアプリ、すること に promo をえらんで動かす。`asc.py promo` が、公開中・リリース待ち・直せる版の、同じ言語のプロモーション用テキストを入れかえる

- 同じ文なら送らない。store/ に文がない言語はさわらない。審査中の版は断られることがある（警告だけで続ける）
- テストは `python3 scripts/test_asc_promo.py`（にせの App Store Connect。ios.yml の check でも動く）

## ゲームから呼べる関数（shell/Sources/GameBridge.swift）

アプリの中だけ window に入る。ゲームは「あるときだけ呼ぶ」書き方にする（ブラウザでは今までどおり）。

| 関数 | 中身 |
| --- | --- |
| `APP_HAPTIC(kind)` | 振動。`light` `medium` `heavy` `success` `warning` `error` `select`（同じ kind は 50ms に1回まで） |
| `APP_SHARE(text)` | 共有メニュー。app.json の `storeUrl` があれば、改行してあとに足す |
| `APP_REVIEW()` | App Store のレビューのお願い（StoreKit）。同じバージョンでは1回だけ、1.5秒待ってほかの画面が出ていないときに。出すかは Apple が決める（365日に3回まで・TestFlight では出ない） |
| `APP_GAMECENTER` | Game Center にログインできたら `true`（そのとき window に `app-gamecenter` イベント） |
| `APP_ACHIEVE(id, percent)` | 実績を報告（`percent` はなくてよい＝100）。ログイン前はためて、ログインのあとに送る。100% を送れたものはもう送らない。何回呼んでもよい |
| `APP_ACHIEVEMENTS()` | 実績の画面を開く |
| `APP_SCORE(n)` | 最高記録を送る（整数。ログイン前はいちばん大きい値を1つためて、ログインのあとに送る）。ランキングがあるアプリだけ |
| `APP_RANKING()` | ランキング（全員・全期間）を開く。ランキングがあるアプリだけ |
| `APP_NOTIFY_SET(list)` | 先の通知の予約を全部入れかえる（空なら全部消す）。`list`＝`[{id, at（ミリ秒・壁の時計）, title, body}]`・60こまで。はじめて空でない list で iOS の許可を聞く。アプリが前にいるあいだは出さず、前に出たら届いた通知を片づける。app.json の `"notifications": true` のアプリだけ（むかいの席） |
| `APP_KEEP_AWAKE(on)` | `true` で画面を自動で暗くしない・`false` でもとに戻す（isIdleTimerDisabled）。app.json の `"keepAwake": true` のアプリだけ |
| `APP_SHARE_IMAGE(dataURL, text)` | 絵つきの共有メニュー（PNG か JPEG の data URL・40MB まで）。「画像を保存」もできる。`storeUrl` があれば文のあとに改行して足す。返り値はない（ゲームは押したあと少し受けない）。app.json の `"shareImage": true` のアプリだけ（星屑テラリウム・Info.plist に写真に足すときの説明も入る） |
| `APP_AD_REWARD()` など | ごほうび動画の広告。下の「ごほうび動画の広告」。app.json の `"ads"` のアプリだけ |

Game Center の関数は、Game Center を使うアプリ（下の gamecenter.json があるか、app.json に `"gameCenter": {"leaderboard": "<ID>"}`）だけ。

## Game Center（ゲームの docs/kobo/gamecenter.json・asc.py setup --game-center・gc-pending・submit-review）

形と決まりはプロジェクトの claude/gamecenter-spec.md。ゲームのリポジトリの `docs/kobo/gamecenter.json`（game.ref の中）に、ランキング（`leaderboard`：id・name・suffix）と実績（`achievements`：id・points・hidden・image・ja と en-US の name・before・after）を書き、バッジの絵を `docs/kobo/achievements/<id>.png` に置く。

- 点検：`python3 scripts/gamecenter.py <ゲームのリポジトリ>/docs/kobo/gamecenter.json [--leaderboard <app.json の ID>]`（Pillow が要る）。prepare.py もビルドのたびに同じ点検をして、まちがいがあれば止める
  - 実績の id は英小文字・数字・_ で100文字まで・重なりなし（出したら変えない）／points は1〜100・合計1000まで／ja と en-US の name・before・after／バッジは 1024×1024 の PNG か JPEG・RGB（透明なし）・72ppi 以上
  - ランキングの id は英数字・_・. で100文字まで。app.json の gameCenter.leaderboard と両方あってちがえば止める（race・hiragana-balance の ID は変えない）
- prepare.py：gamecenter.json があれば、app.json に gameCenter がなくても Game Center を有効にする（entitlements・Info.plist の GameCenter・GameLeaderboardID）。build/<app>/gamecenter/ に写し、`GAMECENTER_JSON` を次のステップに渡す。docs/<app>/privacy.html に Game Center（実績があれば achievements）の文がなければ止める
- pages.py：ゲームの game.ref の gamecenter.json を GitHub から読み、プライバシーポリシーに Game Center の節（最高スコア・取った実績）を入れる。game.ref を上げたら動かしてコミット
- testflight：`asc.py setup --game-center` が Game Center・ランキング（名前と単位は gamecenter.json から。なければ「さいこうきろく」）・実績（referenceName と vendorIdentifier は id・points・showBeforeEarned＝hidden の逆・repeatable なし）・言語ごとの名前と説明・言語ごとのバッジの絵を、なければ作る。何回動かしても同じ（名前・説明・点・隠すか・絵がちがえば直す。直せないときは警告）。gamecenter.json にない実績は消さない（::notice::）
- review：`asc.py gc-pending` がまだ審査に出していないランキング・実績の版（v2 の versions）を調べ、あれば fastlane は審査に出さず、`asc.py submit-review` が reviewSubmissions → reviewSubmissionItems（appStoreVersion・gameCenterLeaderboardVersion・gameCenterAchievementVersion）→ submitted=true で1つの審査にまとめて出す。部品を足せなかったときは出さずに止め（ジョブは赤くしない）、画面で足す手順を ::notice:: に出す。部品がなければ今までどおり fastlane が出す
- テストは scripts/test_gamecenter.py（にせの App Store Connect・ios.yml の check で動く）
- まだ本物で試していないこと：実績のローカライズ（API で 404 になる話がある。なったら警告して画面で入れる）・審査の部品の追加（v2 の versions の state の名前）。最初の review は【ios】のチャットで結果を見る

## オンライン対戦の利用規約とプライバシーポリシー（ゲームの docs/kobo/online.json・pages.py）

オンライン対戦のあるゲーム（いまは sumo）は、ゲームのリポジトリの game.ref の `docs/kobo/online.json` を pages.py が読んで、
`docs/<app>/terms.html`（利用規約）を作り、プライバシーポリシーのはじめの文とオンライン対戦の節をその文にする。中身はゲームのチャットが書く（11/29 司令塔）。

```json
{
  "date": "2026-12-01",
  "privacy": {
    "ja": {"intro": "はじめの文", "sections": [{"h": "見出し", "p": ["段落"], "li": ["箇条書き"]}]},
    "en": {"intro": "...", "sections": [...]}
  },
  "terms": {"ja": {...}, "en": {...}}
}
```

- date＝制定・改定の日（利用規約とプライバシーポリシーの両方に出る）。ja と en はどちらも要る。sections の各節は h と、p か li（文字だけ・HTML と < > は使えない）
- pages.py が足すもの：見出しの帯・「端末に保存するもの」（app.json か pages.json の privacy.stored）・Game Center の節（あれば）・お問い合わせ（いつもの Google フォーム。オンライン対戦のことも、ここから）・「変更」・運営と日付・ページどうしのリンク。子どもの利用は online.json に書く
- online.json の形がちがうと pages.py が止まる（`check_online`）。文を変えたら、ゲームの main に入ったあと game.ref を上げて `python3 scripts/pages.py` → docs/ をコミット
- App Store に出す前のゲーム（ページだけ）：app.json を置かず、pages.json の `"web"` に name・game（repo・ref）・privacy.stored（icon.png はなくてよい）。ビルドの check は app.json のあるアプリだけなので Mac は動かない。トップの一覧（docs/index.html）にも出さない。`"online": true` で online.json がまだないときは、そのゲームのページは作らない（::notice::）
- App Store に出すとき：app.json を足し（pages.json の web の中身を移す）、「App のプライバシー」はデータの収集ありに、ほかの人が作った物を見せる（Guideline 1.2）ので同意・通報・ブロック・連絡先をそろえる

## プレビュー動画（app.json の preview・scripts/preview.py）

アプリの中と同じ HTML を headless Chrome で開き、ページの時計を止めて1コマずつ進めながら撮る（重くてもなめらか・毎回同じ動画）。
iPhone 886×1920・iPad 1200×1600、15〜30秒、30fps、H.264、無音のステレオ AAC。録画はアプリの画面だけで、テロップ・カットイン・指の丸を上に重ねる（Apple 2.3.4）。

| キー | 中身 |
| --- | --- |
| `languages` | 作る言語（ストアの言語） |
| `font`・`style` | テロップのフォント（ゲームに入っている OFL のもの。`build/_fonts` の名前）・見た目（`neon`・`paper`） |
| `capY` | テロップの高さ（画面の上から 0〜1。ゲームの部品にかからない所） |
| `poster` | 表紙のコマ（秒） |
| `seed` | `Math.random` の並び（ゲームより先に入れる。毎回同じ動き） |
| `init` | ゲームより先に動かす JS（Game Center のボタンを出すためのにせの `APP_GAMECENTER` など） |
| `scenes[]` | `len`（秒）・`hash`（`#` のあと）・`js`（読みこんだあと）・`warm`（撮る前に進める秒）・`steps`（`[秒, JS]`）・`captions`（`at`・`to`・`text`〔言語ごとも可〕・`y`）・`cutins` |
| `devices` | 機種ごとに上書きする分（`{"ipad": {"seed": 13}}`。場面の中にも書ける） |

台本の JS で使える道具：`__pv.click(sel)`・`__pv.tap(x,y)`・`__pv.drag(pts,ms)`・`__pv.turn(sel,回数,ms)`・`__pv.hold(sel,ms)`（指の丸も出る）。
ためすときは `python3 scripts/preview.py render <app> --device iphone --lang ja --fast`。

## 宣伝の絵と縦の宣伝動画（app.json の promo・scripts/promo.py）

`promo.headlines`（場面ごとの見出し2行。言語ごとにも書ける）で、スクショを宣伝の絵に包む。iPhone 1320×2868・iPad 2064×2752。元のスクショは `build/<app>/promo/raw`。
見た目は `promo.theme`：`neon`（決めなければこれ）＝案A「ネオンの看板」（紫の夜空・アーチ・光る枠。パチおば）／`paper`＝「画用紙と机」（方眼の画用紙・テープに書いた1行目・墨の2行目と朱の花丸・竹のものさし・白いふちの画面。ひらがなバランス）。paper は `promo.art` にゲームの中の絵（paper・ruler・title）の道を書く。
`promo.motion` があると、縦の宣伝動画（1080×1920・18〜20秒・動く文字）も作る。SNS・あそびトーク用で App Store には送らない。おわりの文は `promo.end.texts`（app.json に `storeUrl` があれば `live`＝「App Storeで配信中」、なければ `soon`＝「配信予定」）。neon のおわりはタイトルから切り出したロゴとおばけ（`promo.end` の logo・ghosts）、paper のおわりはタイトルの絵。paper の場面に `clip`（`from` 秒・`crop` の割合）があると、プレビュー動画（先に preview.py render）のテロップのない所を切り取って画面の中で動かす。
ためすときは `python3 scripts/promo.py shots <app>` → `python3 scripts/promo.py video <app>`（どちらも先に prepare.py と shots.py render）。
`promo.extraVideos` に足すと、別の縦の宣伝動画も作る（`build/<app>/promo/<app>-promo-<name>.mp4`）。いまは theme `sumi`＝「筆と墨」（海外向け・英語の見出し）：和紙に筆の文字（縦書き・ローマ字・朱の判）→ 墨のひと筆の帯の見出しと掛け軸のように開く画面 → 画面いっぱいの墨のひと筆で切りかえ → タイトルの絵の掛け軸。見出しは `promo.headlines` のその言語、フォントは `fonts`（google/fonts の OFL を build/_fonts に取ってくる）。1本だけ作るときは `python3 scripts/promo.py video <app> <name>`（main＝いつもの動画）。

## ごほうび動画の広告（app.json の ads・shell/Sources/GameAds.swift）

AdMob のリワード広告だけ（バナーや勝手に出る広告は作らない）。追跡の許可（ATT）は出さない。`ads` のないアプリには、広告の部品も設定も1つも入らない。

- app.json：テストのあいだは `"ads": {"test": true}`（Google のテスト用の番号）。本物のアプリの設定（同意の確かめ）でためすときは `"ads": {"appId": "ca-app-pub-…~…", "test": true}`（本物のアプリ ID＋テスト用の枠）。本物は `"ads": {"appId": "ca-app-pub-…~…", "rewarded": "ca-app-pub-…/…"}`。形のまちがいと、テスト用のままの store・review は prepare.py が止める（testflight は通す）
- テスト用の広告で testflight に送ったアプリは、審査の前に本物の番号で testflight をやりなおす（review はいちばん新しいビルドを使うため）
- `ads` を入れたら `python3 scripts/pages.py`（プライバシーポリシーに広告の節が入る）。オンライン対戦のあるゲームは、docs/kobo/online.json の「広告はありません」も直す（残っていると pages.py が注意を出す）。App Store の「アプリのプライバシー」の答えも変える
- 部品の版は prepare.py の `ADS_PACKAGES`（Google Mobile Ads 13.13.0・UMP 3.1.0 に固定）。上げるときは scripts/ads_skadnetwork.json も https://developers.google.com/admob/ios/quick-start の一覧とくらべる
- 流れ：起動 → 同意の確かめ（UMP）→ 広告の部品を始める → 1本先に読みこむ。失敗したら 30秒 → 1分 → … 最長10分で読みこみなおす。50分たった広告は取りかえる

| ゲームから見えるもの | 中身 |
| --- | --- |
| `APP_AD_READY` | いま見せられる広告があれば `true`（変わるたびに window に `app-ad` イベント） |
| `APP_AD_REWARD()` | 広告を見せる。Promise で `'rewarded'`（最後まで見た＝ごほうびを渡してよい）・`'closed'`（とちゅうで閉じた）・`'unavailable'`（出せない。すぐ返る）。答えは広告の画面が閉じたあと。同時に1本だけ（重ねて呼ぶと `'unavailable'`）。見せはじめて3分たっても閉じた知らせが来なければ、そこで答える（最後まで見ていれば `'rewarded'`・まだなら `'closed'`） |
| `app-ad-open`・`app-ad-close` | 広告の画面が開く・閉じるときの window のイベント（ゲームが音を止める・もどす） |
| `APP_AD_PRIVACY` | 同意の設定の入口が要る地域なら `true`（変わったときも `app-ad` イベント） |
| `APP_AD_PRIVACY_OPEN()` | 同意の設定の画面を開く |

ゲームは `typeof window.APP_AD_REWARD === 'function'` のときだけボタンを出す（Web と広告のないアプリでは定義されない）。テストは `python3 scripts/test_ads.py`。

## ゲームを足す

1. `apps/<名前>/` に app.json・icon.png・store/・pages.json・ART.md（絵と音の一覧。プロジェクトの claude/game-art-rule.md の A・B・C）を置く（hiragana-balance をまねる）。B の絵はアプリに入れない
   - pages.json の `browserVersion: false`＝ブラウザ版がまだ工房にない（サポートのページは「ほかのゲームは工房で」の文になる）
   - スクショの場面をボタンの click で作りにくいゲームは、ゲームの側に「自動のためし（navigator.webdriver）のときだけ動く」場面を用意して、台本で呼んでもよい（パチおばの `location.hash='shot=play:7'`。人がさわるアプリでは動かない）
   - `"origin": "scheme"` のアプリ（fetch で wasm や曲を読む）は、shots.py が手元の小さなサーバー（127.0.0.1）からゲームを開く（file:// では読めないため）。場面の `"settle": true`＝ページの時計（performance.now）が止まるまで待ってから撮る（作りものの時計で決まった秒に止めるゲーム・紙一重。上限 `settleMax` 秒・ふだん 180）
   - ゲームでないアプリ（むかいの席）：`store.primaryCategory` に `PRODUCTIVITY` など、2つ目のカテゴリは `store.secondaryCategory`（`subcategories` は GAMES のときだけ）。`category` は Info.plist の `public.app-category.<…>`
   - 音：`"audio": "playback"`＝消音スイッチでも鳴る（アプリの音の扱いもページの navigator.audioSession も playback に）。`"backgroundAudio": true`＝裏でも鳴らせる（UIBackgroundModes audio・audio が playback のときだけ）。審査で「裏で鳴らさないのに audio」と戻されないよう、審査のメモに鳴らし方を書く。ふつうのゲームは書かない（ambient＝消音スイッチに従う）
   - 横向きのスクショ：`screenshots.orientation: "landscape"`（2868×1320・2752×2064）
   - iPad の窓の最小の幅：`"minWindowWidth": 480`（ポイント・iPad で窓を細くしたとき。iPhone は関係なし）
   - 起動の守り：`"launchGuard": true`（12/17 むかいの席・窓の最小の幅は iPad だけ・ホーム画面からもどったときの点検は読みこみが終わってから・ページの処理が落ちたときの開きなおしは裏では待ち 60秒に3回まで。ないアプリは前と同じ）
   - 絵つきの共有：`"shareImage": true`＝`window.APP_SHARE_IMAGE(dataURL, text)`（12/15 星屑テラリウム）。ゲームは「APP_SHARE_IMAGE があればそれ → なければ navigator.canShare({files}) → どちらもなければ送るを出さない」。アプリでは navigator.share を当てにしない
2. `python3 scripts/pages.py` で docs/ を作りなおしてコミット
3. Actions で check → スクショを見て OK なら testflight

## 工房の公開の流れにつなぐ

ゲームのリポジトリのリリース（タグ）のあとに、次を送ると TestFlight まで動く（ゲームのリポジトリに、このリポジトリの Actions を動かせるトークンが要る）。

```
gh workflow run ios.yml -R juice0402/ios-kobo -f app=<名前> -f mode=testflight -f ref=<タグ>
```

App Store に出す版は、app.json の `game.ref` をその版に上げてコミットしておく。

審査の「コンテンツの権利」は app.json の `store.thirdPartyContent`（true＝ほかの人が作った素材を使っていて、使う権利がある。フォントや Canva の絵も入る）。testflight・store・review のたびに `asc.py setup` がアプリに送り、review のときは deliver にも渡す。

## Secrets（Apple の鍵）

`ASC_KEY_ID`・`ASC_ISSUER_ID`・`ASC_KEY_P8`（.p8 の中身）・`APPLE_TEAM_ID`。
鍵は App Store Connect の「ユーザとアクセス → 統合 → App Store Connect API」で、役割 Admin のチームキーを作る（クラウドで署名するため Admin が必要）。

## 決まり

- リポジトリに個人情報（本名・住所・電話番号・メールアドレス）を入れない
- Canva の素材・Canva の AI の絵はアプリに入れない（ゲームのファイルを配る形になるため）
- ライセンスのファイルは置かない（著作権は作者のまま）
