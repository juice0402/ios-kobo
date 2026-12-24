#!/usr/bin/env python3
"""App Store Connect API の小さな道具（鍵は GitHub の Secrets から環境変数で受け取る）。

  python3 scripts/asc.py setup      → バンドル ID を登録（なければ）し、アプリができているか調べる。
                                      CONTENT_RIGHTS があれば「コンテンツの権利」をその値にする
  python3 scripts/asc.py setup --game-center
                                    → そのうえで Game Center・リーダーボード（LEADERBOARD_ID）・実績とバッジの絵
                                      （GAMECENTER_JSON＝prepare.py が写した gamecenter.json）を用意する
  python3 scripts/asc.py gc-pending A → アプリ A の版といっしょに審査に出す Game Center の部品があるか（gc_pending=true/false）
  python3 scripts/asc.py submit-review A
                                    → 版と Game Center の部品を1つの審査にまとめて出す（足せなければ出さずに手順を出す）
  python3 scripts/asc.py key-json F → fastlane 用の鍵ファイルを F に書く
  python3 scripts/asc.py previews D → D（build/<app>/previews）のプレビュー動画を、直せるバージョンに送る（前のは入れかえ）
  python3 scripts/asc.py analytics A → アプリ A の App Store の数字（表示回数・ページの表示・ダウンロード）を
                                      build/A/metrics/A.csv と A-territory.csv（国ごと）に足す（Analytics Reports API。BUNDLE_ID はいらない）
  python3 scripts/asc.py experiment A D [--percent 50] [--name 名前]
                                    → アプリ A の公開中のページに、D（fastlane/screenshots と同じ並び）のスクショで
                                      プロダクトページの最適化のテストを作る（準備中の同じ名前のテストは入れかえ。
                                      審査への提出と開始はしない。BUNDLE_ID はいらない）
  python3 scripts/asc.py attach A D → D（枝 review-media の A/）の画面収録などを、アプリ A の直せる版の
                                      審査の添付ファイルにする（同じ名前は入れかえ。BUNDLE_ID はいらない）
  python3 scripts/asc.py promo A    → アプリ A の公開中の版（と直せる版）のプロモーション用テキストを
                                      store/<言語>/promotional_text.txt にそろえる（審査なし。BUNDLE_ID はいらない）

環境変数: ASC_KEY_ID, ASC_ISSUER_ID, ASC_KEY_P8, BUNDLE_ID, APP_NAME_EN, CONTENT_RIGHTS（空でもよい。Game Center は LEADERBOARD_ID・GAMECENTER_JSON。どちらも空でよい）
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import jwt  # PyJWT（cryptography と一緒に入れる）

ROOT = "https://api.appstoreconnect.apple.com"
API = ROOT + "/v1"


def env(name):
    v = os.environ.get(name, "").strip()
    if not v:
        sys.exit(f"::error::{name} がありません（GitHub の Secrets を確かめてください）")
    return v


def private_key():
    key = env("ASC_KEY_P8").replace("\\n", "\n")
    if "BEGIN PRIVATE KEY" not in key:
        sys.exit("::error::ASC_KEY_P8 は .p8 ファイルの中身を -----BEGIN PRIVATE KEY----- から丸ごと貼ってください")
    return key


def token():
    now = int(time.time())
    return jwt.encode({"iss": env("ASC_ISSUER_ID"), "iat": now, "exp": now + 1000, "aud": "appstoreconnect-v1"},
                      private_key(), algorithm="ES256", headers={"kid": env("ASC_KEY_ID"), "typ": "JWT"})


class ApiError(Exception):
    def __init__(self, code, text):
        super().__init__(f"{code} {text}")
        self.code = code


def call(method, path, body=None, soft=False):
    """soft=True のときは止めずに ApiError を投げる（呼んだ側で警告にする）"""
    url = ROOT + path if path.startswith("/v2/") else API + path   # v2 の道（/v2/…）はそのまま、ほかは v1
    req = urllib.request.Request(url, method=method,
                                 data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": f"Bearer {token()}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        detail = _brief(e.read().decode(errors="ignore"))
        if soft:
            raise ApiError(e.code, f"{method} {path} → {detail}")
        sys.exit(f"::error::App Store Connect API {method} {path} → {e.code} {detail}")


def _brief(text, limit=1500):
    """API のエラーを短く：errors と associatedErrors の code・detail・source だけを並べる（11/28 600 文字で切れて、肝心の理由が見えなかった）"""
    try:
        errs = json.loads(text).get("errors") or []
    except ValueError:
        return text[:limit]
    out = []
    def one(e, pre=""):
        src = e.get("source") or {}
        where = src.get("pointer") or src.get("parameter") or ""
        out.append(f"{pre}{e.get('code', '')}: {e.get('detail') or e.get('title') or ''}{' (' + where + ')' if where else ''}")
    for e in errs:
        one(e)
        for res, subs in ((e.get("meta") or {}).get("associatedErrors") or {}).items():
            for s in subs:
                one(s, pre=f"  └ {res.rsplit('/', 1)[-1][:8]} ")
    return (" / ".join(out) or text)[:limit]


def output(key, value):
    print(f"{key}={value}")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"{key}={value}\n")


def setup(game_center=False):
    bundle = env("BUNDLE_ID")
    q = urllib.parse.urlencode({"filter[identifier]": bundle, "limit": 200})
    found = [d for d in call("GET", f"/bundleIds?{q}").get("data", []) if d["attributes"]["identifier"] == bundle]
    if found:
        print(f"バンドル ID {bundle}: 登録ずみ")
    else:
        name = "".join(c for c in env("APP_NAME_EN") if c.isalnum() or c == " ")[:60] or "Game"
        call("POST", "/bundleIds", {"data": {"type": "bundleIds", "attributes": {
            "identifier": bundle, "name": name, "platform": "IOS"}}})
        print(f"バンドル ID {bundle}: 登録しました")
    q = urllib.parse.urlencode({"filter[bundleId]": bundle})
    apps = [d for d in call("GET", f"/apps?{q}").get("data", []) if d["attributes"]["bundleId"] == bundle]
    if apps:
        print(f"App Store Connect のアプリ: あり（{apps[0]['attributes']['name']}）")
        output("has_app", "true")
        set_content_rights(apps[0])
        if game_center:
            # うまくいかなくても TestFlight には送る（警告だけ。App Store Connect の画面でも作れる）
            try:
                setup_game_center(apps[0]["id"])
            except (ApiError, OSError, ValueError, KeyError, TypeError) as e:  # 通信・時間切れ・壊れた返事も警告だけ
                print(f"::warning::Game Center の用意ができませんでした（App Store Connect の画面で作ってください）: {e}")
    else:
        print(f"::warning::App Store Connect にまだアプリがありません。「新規 App」で {bundle} をえらんで作ってください")
        output("has_app", "false")


def set_content_rights(app):
    """app.json の store.thirdPartyContent（prepare.py が CONTENT_RIGHTS にする）を、アプリの contentRightsDeclaration に。
    同じならなにもしない。うまくいかなくても止めない（App Store Connect の画面の「App 情報」でも選べる）"""
    want = os.environ.get("CONTENT_RIGHTS", "")
    if not want:
        return
    if app["attributes"].get("contentRightsDeclaration") == want:
        print(f"コンテンツの権利: {want}（そのまま）")
        return
    try:
        call("PATCH", f"/apps/{app['id']}", {"data": {"type": "apps", "id": app["id"],
                                                      "attributes": {"contentRightsDeclaration": want}}}, soft=True)
        print(f"コンテンツの権利: {want} にしました")
    except (ApiError, OSError, ValueError) as e:
        print(f"::warning::コンテンツの権利を送れませんでした（App Store Connect の「App 情報」で選んでください）: {e}")


# リーダーボードの決まり（全部のゲームで共通：整数・大きい順・最高記録を残す）
LEADERBOARD = {"referenceName": "Best Score", "defaultFormatter": "INTEGER",
               "submissionType": "BEST_SCORE", "scoreSortType": "DESC"}
LEADERBOARD_NAMES = {"ja": "さいこうきろく", "en-US": "Best Score"}   # gamecenter.json に leaderboard.name がないとき


def gc_config():
    """prepare.py が写した gamecenter.json（GAMECENTER_JSON。なければ None）を読んで点検する（scripts/gamecenter.py）"""
    path = os.environ.get("GAMECENTER_JSON", "").strip()
    if not path:
        return None
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import gamecenter
    try:
        return gamecenter.load(path)
    except gamecenter.GameCenterError as e:
        raise ValueError(f"gamecenter.json: {e}")


def gc_detail(app_id, create=False):
    """アプリの Game Center（gameCenterDetail）の id。なければ create のときだけ作る（作らないときは None）"""
    try:
        detail = call("GET", f"/apps/{app_id}/gameCenterDetail", soft=True).get("data")
    except ApiError as e:
        if e.code != 404:
            raise
        detail = None
    if detail:
        if create:
            print("Game Center: 有効")
        return detail["id"]
    if not create:
        return None
    detail = call("POST", "/gameCenterDetails", {"data": {"type": "gameCenterDetails", "relationships": {
        "app": {"data": {"type": "apps", "id": app_id}}}}}, soft=True)["data"]
    print("Game Center: 有効にしました")
    return detail["id"]


def setup_game_center(app_id):
    """アプリの Game Center（gameCenterDetail）・リーダーボード（LEADERBOARD_ID）・実績（GAMECENTER_JSON）を、なければ作る。
    何回動かしても同じ（あるものは作らない。名前・説明・点・隠すかがちがえば直す。直せないときは警告だけ）。
    gamecenter.json にない実績は消さない（::notice:: だけ。出した実績は消せず、ID も使い回せないため）"""
    gc = gc_config()
    lb_id = os.environ.get("LEADERBOARD_ID", "").strip()
    if not lb_id and not gc:
        sys.exit("::error::LEADERBOARD_ID も GAMECENTER_JSON もありません（prepare.py のあとに動かす）")
    detail = gc_detail(app_id, create=True)
    if lb_id:
        setup_leaderboard(detail, lb_id, (gc or {}).get("leaderboard"))
    if gc and gc["achievements"]:
        setup_achievements(detail, gc["achievements"])
    print("::notice::Game Center のランキングと実績は、審査（mode review）のときに版といっしょに出す（scripts/asc.py gc-pending・submit-review）")


def setup_leaderboard(detail, lb_id, conf=None):
    names = (conf or {}).get("name") or LEADERBOARD_NAMES
    suffix = (conf or {}).get("suffix") or {}
    boards = call("GET", f"/gameCenterDetails/{detail}/gameCenterLeaderboards?limit=200", soft=True).get("data", [])
    board = next((b for b in boards if b["attributes"].get("vendorIdentifier") == lb_id), None)
    if board:
        print(f"リーダーボード {lb_id}: あり")
    else:
        board = call("POST", "/gameCenterLeaderboards", {"data": {
            "type": "gameCenterLeaderboards",
            "attributes": {**LEADERBOARD, "vendorIdentifier": lb_id},
            "relationships": {"gameCenterDetail": {"data": {"type": "gameCenterDetails", "id": detail}}}}},
            soft=True)["data"]
        print(f"リーダーボード {lb_id}: 作りました")

    have = {l["attributes"].get("locale"): l for l in
            call("GET", f"/gameCenterLeaderboards/{board['id']}/localizations?limit=50", soft=True).get("data", [])}
    for locale, name in names.items():
        want = {"name": name}
        if suffix.get(locale):
            want["formatterSuffix"] = suffix[locale]
            want["formatterSuffixSingular"] = suffix[locale]
        old = have.get(locale)
        if old is None:
            call("POST", "/gameCenterLeaderboardLocalizations", {"data": {
                "type": "gameCenterLeaderboardLocalizations",
                "attributes": {"locale": locale, **want},
                "relationships": {"gameCenterLeaderboard": {"data": {"type": "gameCenterLeaderboards", "id": board["id"]}}}}},
                soft=True)
            print(f"リーダーボードの名前 {locale}: {name}")
        elif any(old["attributes"].get(k) != v for k, v in want.items()):
            soft_patch("gameCenterLeaderboardLocalizations", old["id"], want, f"リーダーボードの名前 {locale}")


def soft_patch(kind, rid, attrs, label):
    """直せるときだけ直す（審査に出したあとのものなど、断られたら警告だけ）"""
    try:
        call("PATCH", f"/{kind}/{rid}", {"data": {"type": kind, "id": rid, "attributes": attrs}}, soft=True)
        print(f"{label}: 直しました（{', '.join(attrs)}）")
        return True
    except ApiError as e:
        print(f"::warning::{label} を直せませんでした（App Store Connect の画面で確かめてください）: {e}")
        return False


def setup_achievements(detail, achievements):
    """gamecenter.json の実績を、なければ作る（順番：実績 → 言語ごとの名前と説明 → 言語ごとのバッジの絵）"""
    have = {a["attributes"].get("vendorIdentifier"): a for a in
            call("GET", f"/gameCenterDetails/{detail}/gameCenterAchievements?limit=200", soft=True).get("data", [])}
    made = 0
    for a in achievements:
        try:
            made += setup_achievement(detail, a, have.get(a["id"]))
        except (ApiError, OSError, ValueError, KeyError, TypeError) as e:   # 1つ失敗しても、ほかの実績は進める
            print(f"::warning::実績 {a['id']} を用意できませんでした（App Store Connect の画面で確かめてください）: {e}")
    extra = sorted(set(have) - {a["id"] for a in achievements})
    if extra:
        print(f"::notice::gamecenter.json にない実績が App Store Connect にあります（消していない）: {'・'.join(extra)}")
    print(f"実績: {len(achievements)} こ（新しく作った {made} こ）")


def setup_achievement(detail, a, old):
    attrs = {"points": a["points"], "showBeforeEarned": not a["hidden"]}
    made = 0
    if old is None:
        old = call("POST", "/gameCenterAchievements", {"data": {
            "type": "gameCenterAchievements",
            "attributes": {"referenceName": a["id"], "vendorIdentifier": a["id"], "repeatable": False, **attrs},
            "relationships": {"gameCenterDetail": {"data": {"type": "gameCenterDetails", "id": detail}}}}}, soft=True)["data"]
        print(f"実績 {a['id']}: 作りました（{a['points']} 点{'・隠し' if a['hidden'] else ''}）")
        made = 1
    elif any(old["attributes"].get(k) != v for k, v in attrs.items()):
        soft_patch("gameCenterAchievements", old["id"], attrs, f"実績 {a['id']}")
    try:
        locs = call("GET", f"/gameCenterAchievements/{old['id']}/localizations?limit=50", soft=True).get("data", [])
    except ApiError as e:
        if e.code != 404:
            raise
        # 実績のローカライズが 404 になることがある（Apple のフォーラム 772800）。止めずに画面で入れてもらう
        print(f"::warning::実績 {a['id']} の名前と説明を API で読めません（404）。App Store Connect の画面で入れてください")
        return made
    have = {l["attributes"].get("locale"): l for l in locs}
    # ja・en-US と、足した言語（gamecenter.py の EXTRA_LOCALES。load が決まった順でならべる）
    for locale in [k for k, v in a.items() if isinstance(v, dict) and "before" in v]:
        t = a[locale]
        want = {"name": t["name"], "beforeEarnedDescription": t["before"], "afterEarnedDescription": t["after"]}
        loc = have.get(locale)
        if loc is None:
            loc = call("POST", "/gameCenterAchievementLocalizations", {"data": {
                "type": "gameCenterAchievementLocalizations", "attributes": {"locale": locale, **want},
                "relationships": {"gameCenterAchievement": {"data": {"type": "gameCenterAchievements", "id": old["id"]}}}}},
                soft=True)["data"]
            print(f"実績 {a['id']} {locale}: {t['name']}")
        elif any(loc["attributes"].get(k) != v for k, v in want.items()):
            soft_patch("gameCenterAchievementLocalizations", loc["id"], want, f"実績 {a['id']} {locale} の文")
        setup_achievement_image(loc["id"], a, locale)
    return made


def setup_achievement_image(loc_id, a, locale):
    """言語ごとのバッジの絵。同じ名前・同じ大きさで処理ずみなら送らない。ちがう絵があれば消してから送る（1つの言語に1枚）"""
    import hashlib
    path = a["image"]
    with open(path, "rb") as f:
        data = f.read()
    name = f"{a['id']}{os.path.splitext(str(path))[1].lower()}"
    try:
        img = call("GET", f"/gameCenterAchievementLocalizations/{loc_id}/gameCenterAchievementImage", soft=True).get("data")
    except ApiError as e:
        if e.code != 404:
            raise
        img = None
    if img:
        at = img.get("attributes") or {}
        if at.get("fileName") == name and at.get("fileSize") == len(data) and \
                (at.get("assetDeliveryState") or {}).get("state") in ("COMPLETE", "UPLOAD_COMPLETE"):
            return
        call("DELETE", f"/gameCenterAchievementImages/{img['id']}", soft=True)
    made = call("POST", "/gameCenterAchievementImages", {"data": {
        "type": "gameCenterAchievementImages", "attributes": {"fileName": name, "fileSize": len(data)},
        "relationships": {"gameCenterAchievementLocalization": {"data": {
            "type": "gameCenterAchievementLocalizations", "id": loc_id}}}}}, soft=True)["data"]
    for op in made["attributes"].get("uploadOperations") or []:
        put_bytes(op, data)
    call("PATCH", f"/gameCenterAchievementImages/{made['id']}", {"data": {
        "type": "gameCenterAchievementImages", "id": made["id"],
        "attributes": {"uploaded": True}}}, soft=True)   # 実績の絵は sourceFileChecksum を受けつけない（11/27 本物で 409）
    print(f"実績 {a['id']} {locale}: バッジの絵を送りました{'（前の絵は入れかえ）' if img else ''}")


# ---------------------------------------------------------------- Game Center の部品を版といっしょに審査に出す
# 審査の3つの手順（reviewSubmissions → reviewSubmissionItems → PATCH submitted=true）。
# 部品＝まだ審査を通っていないランキング・実績の版（v2 の gameCenterLeaderboardVersions・gameCenterAchievementVersions）。
# 部品がないアプリは今までどおり fastlane deliver が審査に出す（ios.yml の review）。
GC_SUBMITTABLE = {"PREPARE_FOR_SUBMISSION", "READY_FOR_REVIEW", "DEVELOPER_ACTION_NEEDED", "REJECTED", "DEVELOPER_REJECTED"}
GC_MANUAL = ("App Store Connect の画面で：アプリ →「App Store」の版 →「Game Center」の欄でランキングと実績を足す"
             " →「審査用に追加」→ 右上の「審査に提出」")


def gc_versions(kind, rid):
    """ランキングか実績の版のうち、まだ審査に出していないもの [(id, state)]"""
    vs = call("GET", f"/v2/{kind}/{rid}/versions?limit=50", soft=True).get("data", [])
    return [(v["id"], (v.get("attributes") or {}).get("state")) for v in vs
            if (v.get("attributes") or {}).get("state") in GC_SUBMITTABLE]


def gc_pending_items(app_id):
    """版といっしょに出す Game Center の部品 [(関係の名前, 型, id, 名前)]。このアプリのもの（LEADERBOARD_ID・gamecenter.json）だけ"""
    gc = gc_config()
    lb_id = os.environ.get("LEADERBOARD_ID", "").strip()
    want_ach = {a["id"] for a in (gc or {}).get("achievements", [])}
    detail = gc_detail(app_id)
    if not detail or (not lb_id and not want_ach):
        return []
    items = []
    if lb_id:
        for b in call("GET", f"/gameCenterDetails/{detail}/gameCenterLeaderboards?limit=200", soft=True).get("data", []):
            if b["attributes"].get("vendorIdentifier") == lb_id:
                items += [("gameCenterLeaderboardVersion", "gameCenterLeaderboardVersions", vid, f"ランキング {lb_id}（{st}）")
                          for vid, st in gc_versions("gameCenterLeaderboards", b["id"])]
    if want_ach:
        for a in call("GET", f"/gameCenterDetails/{detail}/gameCenterAchievements?limit=200", soft=True).get("data", []):
            aid = a["attributes"].get("vendorIdentifier")
            if aid in want_ach:
                items += [("gameCenterAchievementVersion", "gameCenterAchievementVersions", vid, f"実績 {aid}（{st}）")
                          for vid, st in gc_versions("gameCenterAchievements", a["id"])]
    return items


def gc_pending(app):
    """審査の前に：Game Center の部品があるか（gc_pending=true なら fastlane は審査に出さず、submit-review が出す）。
    読めなかったときは false（今までどおり fastlane で出し、画面で足す手順を出す）"""
    try:
        conf_app, _ = review_version(app)
        items = gc_pending_items(conf_app["id"])
    except (SystemExit, ApiError, OSError, ValueError, KeyError, TypeError) as e:   # 直せる版がない・API で止まった も
        print(f"::warning::Game Center の部品を調べられませんでした。審査は今までどおり出します: {e}")
        print(f"::notice::最初のランキングと実績は版といっしょの審査が要る。{GC_MANUAL}（版を出す前に）")
        output("gc_pending", "false")
        return []
    for _, _, _, label in items:
        print(f"審査に出す部品: {label}")
    if not items:
        print("Game Center の部品: 審査に出すものなし（今までどおり fastlane で出す）")
    output("gc_pending", "true" if items else "false")
    return items


def attach_build(conf_app, ver):
    """版に、同じ版の番号の、使えるいちばん新しいビルドをつける（ついているビルドが古ければ取りかえる）。
    fastlane deliver はビルドを審査に出すときにだけ選ぶので、Game Center の部品があって deliver で出さないとき
    版にビルドがなく、reviewSubmissionItems が「not in valid state」で断られた（11/28）。
    戻された版を直したビルドで出しなおすとき、前のビルドがついたままだった（12/1 シップと PATH）"""
    vs = ver["attributes"].get("versionString")
    now = (call("GET", f"/appStoreVersions/{ver['id']}/build").get("data") or {})
    name = lambda b: (b.get("attributes") or {}).get("version", b["id"])
    q = urllib.parse.urlencode({"filter[app]": conf_app["id"], "filter[preReleaseVersion.version]": vs,
                                "filter[processingState]": "VALID", "sort": "-uploadedDate", "limit": 1})
    builds = call("GET", f"/builds?{q}").get("data", [])
    if not builds:
        if now.get("id"):
            print(f"版 {vs} のビルド: {name(now)}（ついている）")
            return now["id"]
        sys.exit(f"::error::版 {vs} に使えるビルドがありません（testflight を先に動かし、処理が終わってから）")
    b = builds[0]
    if now.get("id") == b["id"]:
        print(f"版 {vs} のビルド: {name(now)}（ついている・いちばん新しい）")
        return now["id"]
    call("PATCH", f"/appStoreVersions/{ver['id']}/relationships/build", {"data": {"type": "builds", "id": b["id"]}})
    print(f"版 {vs} にビルド {name(b)} をつけました" + (f"（前は {name(now)}）" if now.get("id") else ""))
    return b["id"]


def submit_review(app):
    """版と Game Center の部品を1つの審査にまとめて出す。部品を足せなかったときは出さずに止め（ジョブは赤くしない）、
    画面で足す手順を出す（最初のランキングと実績は版といっしょでないと出せないため）。出したら True"""
    conf_app, ver = review_version(app)
    items = gc_pending_items(conf_app["id"])
    attach_build(conf_app, ver)
    q = urllib.parse.urlencode({"filter[app]": conf_app["id"], "filter[platform]": "IOS",
                                "filter[state]": "READY_FOR_REVIEW,UNRESOLVED_ISSUES"})
    found = call("GET", f"/reviewSubmissions?{q}").get("data", [])
    state = lambda x: (x.get("attributes") or {}).get("state") or "READY_FOR_REVIEW"
    for x in found:
        print(f"審査: {x['id']}（{state(x)}）")
    back = [x for x in found if state(x) == "UNRESOLVED_ISSUES"]
    if back:
        # 戻された審査（未解決の問題）には、版と Game Center の部品がもう入っている → ビルドを取りかえて、それをそのまま出しなおす。
        # 前の回に作ってしまった下書き（READY_FOR_REVIEW）は消す（同じ版が2つの審査に入らないように）
        # 下書きは取り消せない（Resource is not in cancellable state・12/1）ので、中の物を抜いて空にする
        for x in found:
            if state(x) == "READY_FOR_REVIEW":
                for it in call("GET", f"/reviewSubmissions/{x['id']}/items?limit=50").get("data", []):
                    try:
                        call("DELETE", f"/reviewSubmissionItems/{it['id']}", soft=True)
                        print(f"審査の下書き {x['id']}: {it['id']} を抜きました（戻された審査で出しなおすため）")
                    except ApiError as e:
                        print(f"::warning::審査の下書き {x['id']} から {it['id']} を抜けませんでした: {e}")
        sub = back[0]["id"]
        # 戻された審査の中の物（版・Game Center の部品）に「直した」（resolved）の印をつけてから出しなおす
        for it in call("GET", f"/reviewSubmissions/{sub}/items?limit=50").get("data", []):
            st = (it.get("attributes") or {}).get("state")
            print(f"戻された審査の中: {it['id']}（{st}）")
            if st == "REJECTED":   # 戻された物だけ（READY_FOR_REVIEW の部品は resolved をつけられない）
                try:
                    call("PATCH", f"/reviewSubmissionItems/{it['id']}", {"data": {"type": "reviewSubmissionItems", "id": it["id"],
                                                                         "attributes": {"resolved": True}}}, soft=True)
                    print(f"  {it['id']}: 直した（resolved）の印をつけました")
                except ApiError as e:
                    print(f"::warning::{it['id']} に resolved をつけられませんでした: {e}")
        for k in range(4):   # ビルドを取りかえた直後は「Version is not ready to be submitted yet, please try again later」のことがある
            try:
                call("PATCH", f"/reviewSubmissions/{sub}", {"data": {"type": "reviewSubmissions", "id": sub,
                                                                   "attributes": {"submitted": True}}}, soft=True)
                break
            except ApiError as e:
                if k == 3 or "try again later" not in str(e):
                    raise
                print(f"まだ出しなおせない（{k + 1}回目）。30秒待ってもう一度")
                time.sleep(30)
        print(f"::notice::戻された審査を出しなおしました（{sub}・版と Game Center の部品はそのまま）")
        output("submitted", "true")
        return True
    subs = [x["id"] for x in found]
    if subs:
        sub = subs[0]
        print("審査の下書き: あり（それに足す）")
    else:
        sub = call("POST", "/reviewSubmissions", {"data": {"type": "reviewSubmissions", "attributes": {"platform": "IOS"},
                   "relationships": {"app": {"data": {"type": "apps", "id": conf_app["id"]}}}}})["data"]["id"]
        print("審査の下書き: 作りました")

    def add(rel, kind, rid, label):
        try:
            call("POST", "/reviewSubmissionItems", {"data": {"type": "reviewSubmissionItems", "relationships": {
                "reviewSubmission": {"data": {"type": "reviewSubmissions", "id": sub}},
                rel: {"data": {"type": kind, "id": rid}}}}}, soft=True)
        except ApiError as e:
            if e.code == 409 and "already" in str(e).lower():   # もう入っている（2回目に動かしたとき）
                print(f"{label}: 審査の下書きに入っている")
                return True
            print(f"::warning::{label} を審査に足せませんでした: {e}")
            return False
        print(f"{label}: 審査の下書きに足しました")
        return True

    ok = add("appStoreVersion", "appStoreVersions", ver["id"], f"版 {ver['attributes'].get('versionString')}")
    if not ok:
        sys.exit("::error::版を審査の下書きに足せませんでした（App Store Connect の画面で確かめてください）")
    failed = [label for rel, kind, rid, label in items if not add(rel, kind, rid, label)]
    if failed:
        print(f"::warning::Game Center の部品を API で足せなかったので、審査にはまだ出していません（{'・'.join(failed)}）")
        print(f"::notice::{GC_MANUAL}")
        output("submitted", "false")
        return False
    call("PATCH", f"/reviewSubmissions/{sub}", {"data": {"type": "reviewSubmissions", "id": sub,
                                                       "attributes": {"submitted": True}}})
    print(f"::notice::審査に出しました（版と Game Center の部品 {len(items)} こ）")
    output("submitted", "true")
    return True


# ---------------------------------------------------------------- App プレビュー（動画）
# scripts/preview.py が作った build/<app>/previews/<言語>/<機種>.mp4 を、いま直せるバージョンの各言語へ送る。
# fastlane deliver は App プレビューを送れないので、App Store Connect API（appPreviewSets・appPreviews）で送る。
PREVIEW_TYPES = {"iphone": "IPHONE_67", "ipad": "IPAD_PRO_3GEN_129"}   # 6.9/6.7 インチ（886×1920。API の型は IPHONE_67 まで）・13 インチ（1200×1600）
EDITABLE = {"PREPARE_FOR_SUBMISSION", "DEVELOPER_REJECTED", "REJECTED", "METADATA_REJECTED", "INVALID_BINARY"}


def put_bytes(op, data):
    """uploadOperations の1つ分（決まった URL・ヘッダーで、決まった範囲のバイトを送る）"""
    chunk = data[op["offset"]:op["offset"] + op["length"]]
    req = urllib.request.Request(op["url"], method=op.get("method", "PUT"), data=chunk,
                                 headers={h["name"]: h["value"] for h in op.get("requestHeaders", [])})
    with urllib.request.urlopen(req, timeout=300) as r:
        r.read()


def upload_preview(set_id, path, frame_tc):
    import hashlib
    with open(path, "rb") as f:
        data = f.read()
    made = call("POST", "/appPreviews", {"data": {"type": "appPreviews", "attributes": {
        "fileName": os.path.basename(path), "fileSize": len(data), "mimeType": "video/mp4", "previewFrameTimeCode": frame_tc},
        "relationships": {"appPreviewSet": {"data": {"type": "appPreviewSets", "id": set_id}}}}}, soft=True)["data"]
    for op in made["attributes"].get("uploadOperations") or []:
        put_bytes(op, data)
    call("PATCH", f"/appPreviews/{made['id']}", {"data": {"type": "appPreviews", "id": made["id"], "attributes": {
        "uploaded": True, "sourceFileChecksum": hashlib.md5(data).hexdigest(), "previewFrameTimeCode": frame_tc}}}, soft=True)
    return made["id"]


def previews(folder):
    """folder（build/<app>/previews）の動画を、いま直せるバージョンの同じ言語・同じ機種の枠に送る（前の動画は入れかえる）。
    うまくいかなくても止めない（警告。文とスクショはもう送ってあるので、ジョブを赤くしない。App Store Connect の画面でも入れられる）"""
    try:
        return send_previews(folder)
    except (SystemExit, Exception) as e:  # noqa: BLE001  鍵・通信・API・preview.json のどれで止まっても警告だけ
        print(f"::warning::プレビュー動画を送れませんでした（App Store Connect の画面で入れてください）: {e}")
        return 0


def send_previews(folder):
    with open(os.path.join(folder, "preview.json"), encoding="utf-8") as f:
        info = json.load(f)
    bundle = env("BUNDLE_ID")
    q = urllib.parse.urlencode({"filter[bundleId]": bundle})
    apps = [d for d in call("GET", f"/apps?{q}", soft=True).get("data", []) if d["attributes"]["bundleId"] == bundle]
    if not apps:
        print(f"::warning::App Store Connect にアプリ {bundle} がないので、プレビュー動画は送りません")
        return 0
    versions = call("GET", f"/apps/{apps[0]['id']}/appStoreVersions?filter[platform]=IOS&limit=20", soft=True).get("data", [])
    ver = next((v for v in versions if v["attributes"].get("appStoreState") in EDITABLE), None)
    if not ver:
        print("::warning::直せるバージョン（提出の準備中など）がないので、プレビュー動画は送りません")
        return 0
    locs = {l["attributes"]["locale"]: l["id"] for l in
            call("GET", f"/appStoreVersions/{ver['id']}/appStoreVersionLocalizations?limit=50", soft=True).get("data", [])}
    sent = 0
    for rel in info["videos"]:
        lang, name = rel.split("/")
        kind = name.rsplit(".", 1)[0]
        loc = locs.get(lang)
        if not loc or kind not in PREVIEW_TYPES:
            print(f"::warning::{rel}: バージョンに {lang} がない（または知らない機種）ので送りません")
            continue
        try:
            sets = call("GET", f"/appStoreVersionLocalizations/{loc}/appPreviewSets?limit=50", soft=True).get("data", [])
            ps = next((s for s in sets if s["attributes"].get("previewType") == PREVIEW_TYPES[kind]), None)
            if not ps:
                ps = call("POST", "/appPreviewSets", {"data": {"type": "appPreviewSets",
                          "attributes": {"previewType": PREVIEW_TYPES[kind]},
                          "relationships": {"appStoreVersionLocalization": {"data": {"type": "appStoreVersionLocalizations", "id": loc}}}}},
                          soft=True)["data"]
            old = [o["id"] for o in call("GET", f"/appPreviewSets/{ps['id']}/appPreviews?limit=10", soft=True).get("data", [])]
            # 新しい動画を入れてから前のを消す（入れるのに失敗しても、前の動画は残る）。1つの枠は3本までなので、3本あれば先に1本だけ消す
            if len(old) >= 3:
                call("DELETE", f"/appPreviews/{old.pop()}", soft=True)
            upload_preview(ps["id"], os.path.join(folder, rel), info.get("poster", "00:00:05:00"))
            for oid in old:
                call("DELETE", f"/appPreviews/{oid}", soft=True)
            print(f"プレビュー動画 {rel} → {PREVIEW_TYPES[kind]}（表紙 {info.get('poster')}）")
            sent += 1
        except (ApiError, OSError, ValueError, KeyError, TypeError) as e:
            print(f"::warning::プレビュー動画 {rel} を送れませんでした（App Store Connect の画面で入れてください）: {e}")
    print("::notice::プレビュー動画は App Store Connect で処理が終わるまで（数分〜）「処理中」になる")
    return sent


# ---------------------------------------------------------------- 審査の添付ファイル（App Review の画面収録など）
# ファイルは main に入れず、枝 review-media の <app>/ に置く（ios.yml の mode attach が build/review/<app> に出す）。
# 同じ名前の添付は入れかえ、名前と大きさが同じで処理ずみなら送らない（store のあとに何度動かしても同じ）。
# 画面で入れたほかの名前の添付はさわらない。審査中の版は直せないので止める。
ATTACH_TYPES = {".mp4", ".mov", ".m4v", ".png", ".jpg", ".jpeg", ".pdf"}


def attach_files(folder):
    if not os.path.isdir(folder):
        return []
    return sorted(os.path.join(folder, n) for n in os.listdir(folder)
                  if os.path.splitext(n)[1].lower() in ATTACH_TYPES and not n.startswith("."))


def review_version(app, missing_ok=False):
    """(アプリ, 直せる版) を返す。app.json の version と同じ版を先に、なければ直せる版のどれか。
    missing_ok：直せる版がまだないときは止めずに (アプリ, None)（公開中のアプリの新しい版は deliver が作る）"""
    with open(f"apps/{app}/app.json", encoding="utf-8") as f:
        conf = json.load(f)
    bundle = conf["bundleId"]
    q = urllib.parse.urlencode({"filter[bundleId]": bundle})
    apps = [d for d in call("GET", f"/apps?{q}").get("data", []) if d["attributes"]["bundleId"] == bundle]
    if not apps:
        sys.exit(f"::error::App Store Connect にアプリ {bundle} がありません（先に「新規 App」）")
    versions = call("GET", f"/apps/{apps[0]['id']}/appStoreVersions?filter[platform]=IOS&limit=20").get("data", [])
    editable = [v for v in versions if v["attributes"].get("appStoreState") in EDITABLE]
    ver = next((v for v in editable if v["attributes"].get("versionString") == conf.get("version")), None) or \
        (editable[0] if editable else None)
    if not ver:
        states = "・".join(f"{v['attributes'].get('versionString')} {v['attributes'].get('appStoreState')}" for v in versions[:3])
        if missing_ok:
            print(f"直せる版がまだありません（いま：{states}）。{conf.get('version')} は deliver が作ります")
            return apps[0], None
        sys.exit(f"::error::添付できる版がありません（審査中・公開中の版は直せない。いま：{states}）")
    return apps[0], ver


def review_detail(ver_id):
    """版の「App Review に関する情報」の id（なければ作る。連絡先は画面で入れる）"""
    try:
        d = call("GET", f"/appStoreVersions/{ver_id}/appStoreReviewDetail", soft=True).get("data")
    except ApiError as e:
        if e.code != 404:
            sys.exit(f"::error::App Review に関する情報を読めませんでした: {e}")
        d = None
    if d:
        return d["id"]
    made = call("POST", "/appStoreReviewDetails", {"data": {"type": "appStoreReviewDetails", "attributes": {},
                "relationships": {"appStoreVersion": {"data": {"type": "appStoreVersions", "id": ver_id}}}}})
    return made["data"]["id"]


def ensure_review_detail(app):
    """版の「App Review に関する情報」がなければ作る（新しいアプリの1回目。deliver は無いと「No data」で止まる・11/30 紙一重）。
    公開中のアプリの新しい版（12/3 PATH・チェイス 1.1.1）は、まだ版がないので何もしない（deliver が版を作り、前の版の情報を引きつぐ）"""
    _, ver = review_version(app, missing_ok=True)
    if ver is None:
        return
    print(f"App Review に関する情報: {review_detail(ver['id'])}（版 {ver['attributes'].get('versionString')}）")


def upload_attachment(detail_id, path, wait=120):
    import hashlib
    with open(path, "rb") as f:
        data = f.read()
    made = call("POST", "/appStoreReviewAttachments", {"data": {"type": "appStoreReviewAttachments", "attributes": {
        "fileName": os.path.basename(path), "fileSize": len(data)},
        "relationships": {"appStoreReviewDetail": {"data": {"type": "appStoreReviewDetails", "id": detail_id}}}}})["data"]
    for op in made["attributes"].get("uploadOperations") or []:
        put_bytes(op, data)
    call("PATCH", f"/appStoreReviewAttachments/{made['id']}", {"data": {"type": "appStoreReviewAttachments", "id": made["id"],
         "attributes": {"uploaded": True, "sourceFileChecksum": hashlib.md5(data).hexdigest()}}})
    state = ""
    for _ in range(max(1, wait // 10)):
        got = call("GET", f"/appStoreReviewAttachments/{made['id']}", soft=True).get("data", {})
        st = (got.get("attributes", {}).get("assetDeliveryState") or {})
        state = st.get("state", "")
        if state == "FAILED":
            sys.exit(f"::error::{os.path.basename(path)} の処理に失敗しました: {st.get('errors')}")
        if state == "COMPLETE" or not wait:
            break
        time.sleep(10)
    return made["id"], state


def attach(app, folder, wait=120):
    """folder のファイルを、直せる版の審査の添付ファイルにする。送った数を返す"""
    files = attach_files(folder)
    if not files:
        print(f"::warning::{folder} に添付するファイルがありません（{'・'.join(sorted(ATTACH_TYPES))}）")
        return 0
    _, ver = review_version(app)
    detail = review_detail(ver["id"])
    old = call("GET", f"/appStoreReviewDetails/{detail}/appStoreReviewAttachments?limit=50").get("data", [])
    sent = 0
    for path in files:
        name, size = os.path.basename(path), os.path.getsize(path)
        same = [o for o in old if o["attributes"].get("fileName") == name]
        if any(o["attributes"].get("fileSize") == size and
               (o["attributes"].get("assetDeliveryState") or {}).get("state") == "COMPLETE" for o in same):
            print(f"{name}: 同じものが添付ずみ（送らない）")
            continue
        new_id, state = upload_attachment(detail, path, wait)
        for o in same:   # 新しいのが入ってから前のを消す
            call("DELETE", f"/appStoreReviewAttachments/{o['id']}", soft=True)
        print(f"{name}（{size / 1e6:.1f}MB）→ 版 {ver['attributes'].get('versionString')} の審査の添付"
              f"（{state or '処理中'}{'・前の同じ名前は入れかえ' if same else ''}）")
        sent += 1
    others = [o["attributes"].get("fileName") for o in old if o["attributes"].get("fileName") not in {os.path.basename(p) for p in files}]
    if others:
        print(f"::notice::ほかの添付も残っています（さわっていない）: {'・'.join(others)}")
    return sent


# ---------------------------------------------------------------- プロモーション用テキスト（審査なしでいつでも変えられる）
# store（fastlane deliver）は直せる版にしか送れない。公開中の版のプロモーション用テキストは、版のローカライズを PATCH して変える。
# 送る先：公開中・リリース待ちの版と、直せる版。審査中の版も試し、断られたら警告だけ。
PROMO_LIMIT = 170
PROMO_STATES = {"READY_FOR_SALE", "PENDING_DEVELOPER_RELEASE", "PENDING_APPLE_RELEASE",
                "WAITING_FOR_REVIEW", "IN_REVIEW"} | EDITABLE
PROMO_SOFT = {"WAITING_FOR_REVIEW", "IN_REVIEW", "PENDING_APPLE_RELEASE"}   # 断られても止めない


def promo_texts(app):
    """{言語: プロモーション用テキスト}（apps/<app>/store/<言語>/promotional_text.txt）"""
    base = f"apps/{app}/store"
    out = {}
    for loc in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        p = os.path.join(base, loc, "promotional_text.txt")
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                t = f.read().strip()
            if len(t) > PROMO_LIMIT:
                sys.exit(f"::error::{p} が {len(t)} 文字です（{PROMO_LIMIT} 文字まで）")
            if t:
                out[loc] = t
    return out


def promo(app):
    """公開中の版などのプロモーション用テキストを、store/<言語>/promotional_text.txt にそろえる。変えた数を返す"""
    texts = promo_texts(app)
    if not texts:
        sys.exit(f"::error::apps/{app}/store/<言語>/promotional_text.txt がありません")
    with open(f"apps/{app}/app.json", encoding="utf-8") as f:
        bundle = json.load(f)["bundleId"]
    q = urllib.parse.urlencode({"filter[bundleId]": bundle})
    apps = [d for d in call("GET", f"/apps?{q}").get("data", []) if d["attributes"]["bundleId"] == bundle]
    if not apps:
        sys.exit(f"::error::App Store Connect にアプリ {bundle} がありません")
    versions = call("GET", f"/apps/{apps[0]['id']}/appStoreVersions?filter[platform]=IOS&limit=20").get("data", [])
    targets = [v for v in versions if v["attributes"].get("appStoreState") in PROMO_STATES]
    if not targets:
        states = "・".join(f"{v['attributes'].get('versionString')} {v['attributes'].get('appStoreState')}" for v in versions[:3])
        sys.exit(f"::error::プロモーション用テキストを送れる版がありません（いま：{states}）")
    changed = 0
    for v in targets:
        vs, state = v["attributes"].get("versionString"), v["attributes"].get("appStoreState")
        locs = call("GET", f"/appStoreVersions/{v['id']}/appStoreVersionLocalizations?limit=50").get("data", [])
        for loc in locs:
            name = loc["attributes"].get("locale")
            if name not in texts:
                print(f"::notice::版 {vs} の {name} は store/ に文がないので、さわっていない")
                continue
            if (loc["attributes"].get("promotionalText") or "").strip() == texts[name]:
                print(f"版 {vs}（{state}）{name}: 同じ文（送らない）")
                continue
            body = {"data": {"type": "appStoreVersionLocalizations", "id": loc["id"],
                             "attributes": {"promotionalText": texts[name]}}}
            try:
                call("PATCH", f"/appStoreVersionLocalizations/{loc['id']}", body, soft=state in PROMO_SOFT)
            except ApiError as e:
                print(f"::warning::版 {vs}（{state}）{name} は変えられませんでした（審査中の版は断られることがある）: {e}")
                continue
            print(f"版 {vs}（{state}）{name}: プロモーション用テキストを変えました")
            changed += 1
    return changed


# ---------------------------------------------------------------- App Store の数字（Analytics Reports API）
# 報告の名前・列・値は Apple のドキュメント（analytics-reports の app-store-discovery-and-engagement・app-download）のとおり。
# 値は大文字・小文字を区別しない（同じドキュメント）。知らない値・足りない列があれば、勝手に数えずに止める。
# 同じ日の数字は、いちばん新しい processingDate のインスタンスだけを使う（前のインスタンスと足すと二重になる。
# Data Completeness and Corrections）。1つのインスタンスの segment は全部足す。
METRIC_COLUMNS = ["date", "impressions", "product_page_views", "first_time_downloads", "redownloads"]
ANALYTICS_REPORTS = {
    # 名前（どれか）: 列 → 数える値。ignore は知っていて数えない値
    "discovery": {"names": {"app store discovery and engagement standard"},
                  "key": "event",
                  "count": {"impression": "impressions", "page view": "product_page_views"},
                  "ignore": {"tap"},
                  # ページの表示はプロダクトページだけ（App 内イベント・開発者のページなどは数えない）
                  "only": {"page view": ("page type", "product page")},
                  "need": {"date", "event", "page type", "counts"}},
    # ダウンロードの報告の API での名前は確かめられていない（ドキュメントの題は App Store Downloads・本文は App Downloads Report）
    "downloads": {"names": {"app downloads standard", "app store downloads standard"},
                  "key": "download type",
                  "count": {"first-time download": "first_time_downloads", "redownload": "redownloads"},
                  "ignore": {"manual update", "auto-update", "restore"},
                  "need": {"date", "download type", "counts"}},
}


class MetricsError(Exception):
    """知らない報告・列・値（勝手に数えずに止める）"""


def all_pages(path):
    """links.next をたどって data を全部（App Store Connect の外の URL には鍵を送らない）"""
    out = []
    while path:
        res = call("GET", path)
        out += res.get("data", [])
        nxt = (res.get("links") or {}).get("next") or ""
        path = (nxt[len(API):] if nxt.startswith(API + "/")
                else nxt[len(ROOT):] if nxt.startswith(ROOT + "/v2/") else None)
    return out


def fetch_segment(url):
    """segment の中身（gzip のタブ区切り）。URL には署名が入っているので、失敗してもログに出さない"""
    import gzip
    try:
        with urllib.request.urlopen(url, timeout=300) as r:
            data = r.read()
    except (urllib.error.URLError, OSError) as e:
        raise MetricsError(f"segment を落とせませんでした（{type(e).__name__} {getattr(e, 'code', '')}）") from None
    return gzip.decompress(data).decode("utf-8-sig") if data[:2] == b"\x1f\x8b" else data.decode("utf-8-sig")


def sum_rows(text, spec, report):
    """1つのファイルを日ごとに足す → {日: {列: 数}}"""
    import csv
    import re
    lines = text.splitlines()
    if not lines:
        return {}
    reader = csv.DictReader(lines, delimiter="\t")
    cols = {(c or "").strip().lower(): c for c in reader.fieldnames or []}
    missing = spec["need"] - set(cols)
    if missing:
        raise MetricsError(f"{report}: 列 {sorted(missing)} がありません（列: {sorted(cols)}）")
    out = {}
    for row in reader:
        day = (row[cols["date"]] or "").strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            raise MetricsError(f"{report}: 知らない形の日付「{day}」")
        got = out.setdefault(day, {})  # 数えない行だけの日も「この報告にある日」にする
        value = (row[cols[spec["key"]]] or "").strip().lower()
        if value in spec["ignore"]:
            continue
        if value not in spec["count"]:
            raise MetricsError(f"{report}: {spec['key']} に知らない値「{value}」があります（数えずに止めます）")
        col, want = spec.get("only", {}).get(value, (None, None))
        if col and (row[cols[col]] or "").strip().lower() != want:
            continue
        field = spec["count"][value]
        try:
            got[field] = got.get(field, 0) + int(float((row[cols["counts"]] or "").strip() or 0))
        except ValueError:
            raise MetricsError(f"{report}: Counts が数ではありません") from None
    return out


def sum_territories(text, spec, report):
    """1つのファイルを日と国ごとに足す → {日: {国: {列: 数}}}。
    国ごとに行を分けて sum_rows に渡す（数え方の決まりを1か所にして、合計とずれないようにする）"""
    import csv
    import io
    lines = text.splitlines()
    if not lines:
        return {}
    reader = csv.reader(lines, delimiter="\t")
    header = next(reader)
    names = [c.strip().lower() for c in header]
    if "territory" not in names:
        raise MetricsError(f"{report}: 列 territory がありません（列: {sorted(names)}）")
    at = names.index("territory")
    groups = {}
    for row in reader:
        if row:
            # 国が空の行は「?」（捨てると合計と合わなくなる）
            groups.setdefault((row[at].strip() if len(row) > at else "") or "?", []).append(row)
    out = {}
    for territory, rows in groups.items():
        buf = io.StringIO()
        csv.writer(buf, delimiter="\t", lineterminator="\n").writerows([header, *rows])
        for day, vals in sum_rows(buf.getvalue(), spec, report).items():
            out.setdefault(day, {})[territory] = vals
    return out


def collect_report(report, spec, by_territory):
    """DAILY のインスタンスを全部落として、日ごとに、いちばん新しいインスタンスの数を使う → {日: {列: 数}}。
    同じ読みこみで、国ごとの数を by_territory["days"]（{日: {国: {列: 数}}}）に入れる。
    国ごとに分けられないときは by_territory["problem"] にわけを入れるだけで、合計は止めない"""
    instances = [i for i in all_pages(f"/analyticsReports/{report['id']}/instances?filter[granularity]=DAILY&limit=200")
                 if i["attributes"].get("granularity", "DAILY") == "DAILY"]
    instances.sort(key=lambda i: i["attributes"].get("processingDate") or "")
    days = {}
    for inst in instances:
        part = {}
        part_territory = {}
        for seg in all_pages(f"/analyticsReportInstances/{inst['id']}/segments?limit=200"):
            text = fetch_segment(seg["attributes"]["url"])
            for day, vals in sum_rows(text, spec, report["attributes"]["name"]).items():
                for k, v in vals.items():
                    part.setdefault(day, {})[k] = part.get(day, {}).get(k, 0) + v
            if by_territory["problem"]:
                continue
            try:
                split = sum_territories(text, spec, report["attributes"]["name"])
            except MetricsError as e:
                by_territory["problem"] = str(e)
                continue
            for day, territories in split.items():
                for territory, vals in territories.items():
                    for k, v in vals.items():
                        got = part_territory.setdefault(day, {}).setdefault(territory, {})
                        got[k] = got.get(k, 0) + v
        # この報告に行がある日は、新しいインスタンスで入れかえ（足さない）
        for day, vals in part.items():
            days[day] = {f: vals.get(f, 0) for f in spec["count"].values()}
            by_territory["days"][day] = part_territory.get(day, {})
    print(f"{report['attributes']['name']}: インスタンス {len(instances)}・{len(days)} 日")
    return days


def read_metrics(path):
    import csv
    if not os.path.exists(path):
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {r["date"]: r for r in csv.DictReader(f) if r.get("date")}


def write_metrics(path, rows):
    import csv
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=METRIC_COLUMNS, lineterminator="\n")
        w.writeheader()
        for day in sorted(rows):
            w.writerow({c: rows[day].get(c, 0) if c != "date" else day for c in METRIC_COLUMNS})


def update_territories(path, reports):
    """国ごとの csv に足す。reports は [(その報告の列, {日: {国: {列: 数}}})]。
    報告にある日は、その報告の列を全部の国で入れかえる（新しい報告にない国は 0）。4つとも 0 の行は書かない。日付 → 国の順"""
    import csv
    fields = METRIC_COLUMNS[1:]
    rows = {}
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                rows[(r["date"], r["territory"])] = {c: int(r[c]) for c in fields}
    for columns, days in reports:
        for (day, _), vals in rows.items():
            if day in days:
                vals.update(dict.fromkeys(columns, 0))
        for day, territories in days.items():
            for territory, vals in territories.items():
                rows.setdefault((day, territory), dict.fromkeys(fields, 0)).update(vals)
    rows = {k: v for k, v in rows.items() if any(v.values())}
    if not rows and not os.path.exists(path):
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["date", "territory", *fields])
        for day, territory in sorted(rows):
            w.writerow([day, territory, *(rows[(day, territory)][c] for c in fields)])
    print(f"{path}: 全部で {len(rows)} 行")


def analytics(app):
    """build/<app>/metrics/<app>.csv に足す（同じ日は新しい数で入れかえ・日付の順）。足した日の数を返す。
    国ごとの数は <app>-territory.csv に（作れないときは注意だけ出して、<app>.csv は書く）。
    報告を頼んだばかりで、まだ報告がないときは 0（最初の報告は24〜48時間後）"""
    with open(f"apps/{app}/app.json", encoding="utf-8") as f:
        bundle = json.load(f)["bundleId"]
    q = urllib.parse.urlencode({"filter[bundleId]": bundle})
    apps = [d for d in call("GET", f"/apps?{q}").get("data", []) if d["attributes"]["bundleId"] == bundle]
    if not apps:
        sys.exit(f"::error::App Store Connect にアプリ {bundle} がありません")
    app_id = apps[0]["id"]
    reqs = [r for r in all_pages(f"/apps/{app_id}/analyticsReportRequests?filter[accessType]=ONGOING&limit=200")
            if r["attributes"].get("accessType", "ONGOING") == "ONGOING" and not r["attributes"].get("stoppedDueToInactivity")]
    if not reqs:
        call("POST", "/analyticsReportRequests", {"data": {"type": "analyticsReportRequests",
             "attributes": {"accessType": "ONGOING"},
             "relationships": {"app": {"data": {"type": "apps", "id": app_id}}}}})
        print("::notice::数字の報告（ONGOING）を頼みました。最初の報告は24〜48時間後に届きます")
        return 0
    reports = all_pages(f"/analyticsReportRequests/{reqs[0]['id']}/reports?limit=200")
    if not reports:
        print("::notice::報告はまだできていません（頼んでから24〜48時間）")
        return 0
    by_name = {r["attributes"].get("name", "").strip().lower(): r for r in reports}
    new = {}
    problem, by_report = "", []
    try:
        for key, spec in ANALYTICS_REPORTS.items():
            report = next((by_name[n] for n in spec["names"] if n in by_name), None)
            if not report:
                raise MetricsError(f"報告 {sorted(spec['names'])} が見つかりません（あるのは {sorted(by_name)}）")
            by_territory = {"days": {}, "problem": problem}
            for day, vals in collect_report(report, spec, by_territory).items():
                new.setdefault(day, {}).update(vals)
            problem = by_territory["problem"]
            by_report.append((list(spec["count"].values()), by_territory["days"]))
    except MetricsError as e:
        sys.exit(f"::error::{e}")
    path = f"build/{app}/metrics/{app}.csv"
    rows = read_metrics(path)
    for day, vals in new.items():
        rows[day] = {**{c: 0 for c in METRIC_COLUMNS[1:]}, **rows.get(day, {}), **vals}
    if not rows:
        print("::notice::まだ数字のある日がありません")
        return 0
    write_metrics(path, rows)
    print(f"{path}: {len(new)} 日を足しました（全部で {len(rows)} 日）")
    if not problem:
        try:
            update_territories(f"build/{app}/metrics/{app}-territory.csv", by_report)
        except (OSError, KeyError, TypeError, ValueError) as e:
            problem = f"{type(e).__name__} {e}"
    if problem:
        print(f"::warning::{app}: 国ごとの数字は書きませんでした（{problem}）")
    return len(new)


# ---------------------------------------------------------------- A/B テスト（プロダクトページの最適化）
# 公開中のバージョンのページに、スクショだけを変えたトリートメントを1つ作る（新しい版はいらない）。
# テスト（v2）は /v2/appStoreVersionExperiments（アプリにつなぐ）。トリートメント・ローカリゼーション・枠・スクショは v1。
# 作るだけ。審査への提出と開始は、しょーくんが App Store Connect の画面でする。
EXPERIMENT_SHOTS = {"iphone": "APP_IPHONE_67", "ipad": "APP_IPAD_PRO_3GEN_129"}   # iPhone 6.9 インチ・iPad 13 インチの枠
EXPERIMENT_LOCALES = ("ja", "en-US")
EXPERIMENT_TREATMENT = "画用紙と机"
EXPERIMENT_NAME = "スクショ 画用紙と机"
EXPERIMENT_EDITABLE = {"PREPARE_FOR_SUBMISSION"}   # 入れかえてよいのは「準備中」だけ（審査中・動いている・終わったテストはさわらない）


def experiment_files(app, folder):
    """{言語: {機種: [png, …]}}（app.json の場面の順）。足りないときは何も送らずに止める"""
    with open(f"apps/{app}/app.json", encoding="utf-8") as f:
        scenes = [s["name"] for s in json.load(f)["screenshots"]["scenes"]]
    out = {}
    for lang in EXPERIMENT_LOCALES:
        for kind in EXPERIMENT_SHOTS:
            files = [p for p in (os.path.join(folder, lang, f"{s}-{kind}.png") for s in scenes) if os.path.exists(p)]
            if not files:
                sys.exit(f"::error::{folder}/{lang} に {kind} のスクショがありません")
            out.setdefault(lang, {})[kind] = files[:10]   # 1つの枠は10枚まで
    return out


def upload_screenshot(set_id, path):
    import hashlib
    with open(path, "rb") as f:
        data = f.read()
    made = call("POST", "/appScreenshots", {"data": {"type": "appScreenshots", "attributes": {
        "fileName": os.path.basename(path), "fileSize": len(data)},
        "relationships": {"appScreenshotSet": {"data": {"type": "appScreenshotSets", "id": set_id}}}}})["data"]
    for op in made["attributes"].get("uploadOperations") or []:
        put_bytes(op, data)
    call("PATCH", f"/appScreenshots/{made['id']}", {"data": {"type": "appScreenshots", "id": made["id"], "attributes": {
        "uploaded": True, "sourceFileChecksum": hashlib.md5(data).hexdigest()}}})
    return made["id"]


def experiment(app, folder, percent=50, name=EXPERIMENT_NAME):
    """テストの id を返す。同じ名前のテストが準備中なら、作らずに中身（割合・トリートメント・スクショ）を入れかえる"""
    if not 1 <= percent <= 100:
        sys.exit("::error::--percent は 1〜100")
    shots = experiment_files(app, folder)
    with open(f"apps/{app}/app.json", encoding="utf-8") as f:
        bundle = json.load(f)["bundleId"]
    q = urllib.parse.urlencode({"filter[bundleId]": bundle})
    apps = [d for d in call("GET", f"/apps?{q}").get("data", []) if d["attributes"]["bundleId"] == bundle]
    if not apps:
        sys.exit(f"::error::App Store Connect にアプリ {bundle} がありません")
    app_id = apps[0]["id"]
    versions = call("GET", f"/apps/{app_id}/appStoreVersions?filter[platform]=IOS&limit=20").get("data", [])
    live = next((v for v in versions if v["attributes"].get("appStoreState") == "READY_FOR_SALE"), None)
    if not live:
        sys.exit("::error::公開中（READY_FOR_SALE）のバージョンがないので、テストは作れません")
    print(f"公開中のバージョン: {live['attributes'].get('versionString', live['id'])}")

    same = [e for e in all_pages(f"/apps/{app_id}/appStoreVersionExperimentsV2?limit=200")
            if e["attributes"].get("name") == name]
    exp = next((e for e in same if e["attributes"].get("state") in EXPERIMENT_EDITABLE), None)
    if exp:
        print(f"テスト「{name}」: 準備中のものがあるので入れかえます")
        if exp["attributes"].get("trafficProportion") != percent:
            call("PATCH", f"/v2/appStoreVersionExperiments/{exp['id']}", {"data": {
                "type": "appStoreVersionExperiments", "id": exp["id"], "attributes": {"trafficProportion": percent}}})
    elif same:
        sys.exit(f"::error::テスト「{name}」は {same[0]['attributes'].get('state')} なので、さわりません（--name で別の名前に）")
    else:
        exp = call("POST", "/v2/appStoreVersionExperiments", {"data": {"type": "appStoreVersionExperiments",
                   "attributes": {"name": name, "platform": "IOS", "trafficProportion": percent},
                   "relationships": {"app": {"data": {"type": "apps", "id": app_id}}}}})["data"]
        print(f"テスト「{name}」を作りました（{percent}% の人に新しいスクショ）")

    treatments = all_pages(f"/v2/appStoreVersionExperiments/{exp['id']}/appStoreVersionExperimentTreatments?limit=50")
    tr = next((t for t in treatments if t["attributes"].get("name") == EXPERIMENT_TREATMENT), None)
    for t in treatments:   # トリートメントは1つだけにする（準備中の自分たちのテストの中だけ）
        if t is not tr:
            call("DELETE", f"/appStoreVersionExperimentTreatments/{t['id']}")
    if not tr:
        tr = call("POST", "/appStoreVersionExperimentTreatments", {"data": {"type": "appStoreVersionExperimentTreatments",
                  "attributes": {"name": EXPERIMENT_TREATMENT},
                  "relationships": {"appStoreVersionExperimentV2": {"data": {"type": "appStoreVersionExperiments", "id": exp["id"]}}}}})["data"]
    locs = {l["attributes"].get("locale"): l for l in all_pages(
        f"/appStoreVersionExperimentTreatments/{tr['id']}/appStoreVersionExperimentTreatmentLocalizations?limit=50")}
    sent = 0
    for lang, kinds in shots.items():
        loc = locs.get(lang) or call("POST", "/appStoreVersionExperimentTreatmentLocalizations", {"data": {
            "type": "appStoreVersionExperimentTreatmentLocalizations", "attributes": {"locale": lang},
            "relationships": {"appStoreVersionExperimentTreatment": {"data": {
                "type": "appStoreVersionExperimentTreatments", "id": tr["id"]}}}}})["data"]
        sets = {s["attributes"].get("screenshotDisplayType"): s for s in all_pages(
            f"/appStoreVersionExperimentTreatmentLocalizations/{loc['id']}/appScreenshotSets?limit=50")}
        for kind, files in kinds.items():
            kind_type = EXPERIMENT_SHOTS[kind]
            ss = sets.get(kind_type) or call("POST", "/appScreenshotSets", {"data": {"type": "appScreenshotSets",
                 "attributes": {"screenshotDisplayType": kind_type},
                 "relationships": {"appStoreVersionExperimentTreatmentLocalization": {"data": {
                     "type": "appStoreVersionExperimentTreatmentLocalizations", "id": loc["id"]}}}}})["data"]
            for old in all_pages(f"/appScreenshotSets/{ss['id']}/appScreenshots?limit=50"):
                call("DELETE", f"/appScreenshots/{old['id']}")
            for path in files:   # 場面の順に入れる（入れた順に並ぶ）
                upload_screenshot(ss["id"], path)
                sent += 1
            print(f"{lang} {kind_type}: {len(files)} 枚")
    output("experiment_id", exp["id"])
    print(f"::notice::テスト「{name}」に {sent} 枚。App Store Connect の「プロダクトページの最適化」で審査に出し、通ったら開始してください")
    return exp["id"]


def key_json(path):
    with open(path, "w") as f:
        json.dump({"key_id": env("ASC_KEY_ID"), "issuer_id": env("ASC_ISSUER_ID"),
                   "key": private_key(), "in_house": False}, f)
    os.chmod(path, 0o600)


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "setup":
        setup(game_center="--game-center" in sys.argv[2:])
    elif len(sys.argv) >= 3 and sys.argv[1] == "gc-pending":
        gc_pending(sys.argv[2])
    elif len(sys.argv) >= 3 and sys.argv[1] == "submit-review":
        submit_review(sys.argv[2])
    elif len(sys.argv) >= 3 and sys.argv[1] == "key-json":
        key_json(sys.argv[2])
    elif len(sys.argv) >= 3 and sys.argv[1] == "previews":
        previews(sys.argv[2])
    elif len(sys.argv) >= 3 and sys.argv[1] == "analytics":
        analytics(sys.argv[2])
    elif len(sys.argv) >= 4 and sys.argv[1] == "attach":
        attach(sys.argv[2], sys.argv[3])
    elif len(sys.argv) >= 3 and sys.argv[1] == "review-detail":
        ensure_review_detail(sys.argv[2])
    elif len(sys.argv) >= 3 and sys.argv[1] == "promo":
        promo(sys.argv[2])
    elif len(sys.argv) >= 4 and sys.argv[1] == "experiment":
        import argparse
        a = argparse.ArgumentParser(prog="asc.py experiment")
        a.add_argument("app")
        a.add_argument("folder")
        a.add_argument("--percent", type=int, default=50)
        a.add_argument("--name", default=EXPERIMENT_NAME)
        o = a.parse_args(sys.argv[2:])
        experiment(o.app, o.folder, o.percent, o.name)
    else:
        sys.exit(__doc__)
