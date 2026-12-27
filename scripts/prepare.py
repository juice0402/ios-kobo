#!/usr/bin/env python3
"""アプリ1つ分の Xcode プロジェクトとストアの文を build/<app>/ に作る。

  python3 scripts/prepare.py <app> [--ref コミットやタグ] [--build-number N] [--mode check|testflight|store|review…]

やること
  1. app.json の game.repo から、ゲームの HTML を決まった版（game.ref）で取ってくる
  2. Google Fonts の読み込みを、使っている文字だけのフォントファイルに置きかえる（ネットなしで同じ見た目）
  3. ネットにつなぐ読み込みが残っていないか点検する（残っていたら止める）
  4. shell/ の Swift と、アイコン・色・言語・Info.plist から XcodeGen の設定を作る
  5. fastlane（deliver）用のストアの文を build/<app>/fastlane/metadata に並べる
  6. ゲームに docs/kobo/gamecenter.json（Game Center のランキングと実績）があれば点検して build/<app>/gamecenter/ に写す
     （形と点検は scripts/gamecenter.py。gamecenter.json があれば app.json に gameCenter がなくても Game Center を有効にする）
  7. app.json に ads があるアプリだけ、ごほうび動画の広告（AdMob）の部品と設定を足す（shell/Sources/GameAds.swift）。
     テスト用の広告のまま --mode store・review なら止める
"""
import argparse
import json
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES_BASE = "https://juice0402.github.io/ios-kobo"
WEIGHT_NAMES = {100: "Thin", 200: "ExtraLight", 300: "Light", 400: "Regular", 500: "Medium",
                600: "SemiBold", 700: "Bold", 800: "ExtraBold", 900: "Black"}
STORE_LIMITS = {"name.txt": 30, "subtitle.txt": 30, "keywords.txt": 100,
                "promotional_text.txt": 170, "description.txt": 4000, "release_notes.txt": 4000}
ALL_ORIENTATIONS = ["UIInterfaceOrientationPortrait", "UIInterfaceOrientationPortraitUpsideDown",
                    "UIInterfaceOrientationLandscapeLeft", "UIInterfaceOrientationLandscapeRight"]

notes = []  # Actions の結果のページに出すメモ


def say(msg):
    print(msg, flush=True)
    notes.append(msg)


def fail(msg):
    print(f"::error::{msg}", flush=True)
    sys.exit(1)


def run(cmd, cwd=None):
    subprocess.run(cmd, cwd=cwd, check=True)


# ---------------------------------------------------------------- 1. ゲームを取ってくる
def fetch_game(app, cfg, ref, game_dir):
    g = cfg["game"]
    src = ROOT / "build" / "_src" / app
    shutil.rmtree(src, ignore_errors=True)
    src.mkdir(parents=True)
    run(["git", "init", "-q"], cwd=src)
    run(["git", "fetch", "-q", "--depth", "1", f"https://github.com/{g['repo']}", ref], cwd=src)
    run(["git", "checkout", "-q", "FETCH_HEAD"], cwd=src)
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=src, text=True).strip()
    game_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src / g.get("file", "index.html"), game_dir / "index.html")
    for extra in g.get("extra", []):  # 画像や音のフォルダなど、HTML のほかに要るもの
        s = src / extra
        if s.is_dir():
            shutil.copytree(s, game_dir / extra, dirs_exist_ok=True)
        else:
            (game_dir / extra).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s, game_dir / extra)
    say(f"ゲーム: {g['repo']} @ {sha[:7]}（ref: {ref}）")
    return sha


# ---------------------------------------------------------------- 2. フォントを同梱
GF_LINK = re.compile(r'<link\b[^>]*href=["\'](https://fonts\.googleapis\.com/css2?\?[^"\']+)["\'][^>]*>\s*', re.I)
GF_PRECONNECT = re.compile(r'<link\b(?=[^>]*preconnect)(?=[^>]*fonts\.g(?:oogleapis|static)\.com)[^>]*>\s*', re.I)


def parse_google_fonts(url):
    """css2?family=Klee+One:wght@400;600 → [("Klee One", [400, 600])]"""
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    out = []
    for fam in q.get("family", []):
        name, _, axes = fam.partition(":")
        weights = []
        if "wght@" in axes:
            tags, _, values = axes.partition("@")
            tag_list = tags.split(",")
            wi = tag_list.index("wght")
            for tup in values.split(";"):
                parts = tup.split(",")
                if "ital" in tag_list and parts[tag_list.index("ital")] == "1":
                    continue  # 斜体は使わない
                w = parts[wi]
                weights += [int(x) for x in w.split("..")] if ".." in w else [int(w)]
        elif axes and "," in axes and axes.replace(",", "").isdigit():
            weights = [int(x) for x in axes.split(",")]  # 古い css?family=Name:400,700
        out.append((name.replace("+", " "), sorted(set(weights or [400]))))
    return out


def open_retry(url, tries=7):
    """raw.githubusercontent.com が混んで 5xx・429 を返すときは、だんだん長く待ってやり直す（404 などはそのまま上げる）"""
    for i in range(tries):
        try:
            return urllib.request.urlopen(url, timeout=60)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or i == tries - 1:
                raise
        except urllib.error.URLError:
            if i == tries - 1:
                raise
        time.sleep(min(90, 8 * 2 ** i) + random.uniform(0, 10))   # 8・16・32・64・90・90秒＋ばらつき（12本の job が同時に取りに行くため）


def download_font(family, weight, cache):
    """google/fonts のリポジトリから TTF を取る。(path, 可変フォントか)"""
    cache.mkdir(parents=True, exist_ok=True)
    folder = family.lower().replace(" ", "")
    stem = family.replace(" ", "")
    style = WEIGHT_NAMES.get(weight, "Regular")
    names = [(f"{stem}-{style}.ttf", False), (f"{stem}[wght].ttf", True)]
    for lic in ("ofl", "apache", "ufl"):
        for fname, variable in names:
            dest = cache / f"{lic}-{fname}"
            if dest.exists():
                return dest, variable
            url = f"https://raw.githubusercontent.com/google/fonts/main/{lic}/{folder}/{urllib.parse.quote(fname)}"
            try:
                with open_retry(url) as r:
                    dest.write_bytes(r.read())
                return dest, variable
            except urllib.error.HTTPError as e:
                if e.code != 404:   # 404＝その名前のファイルがないだけ。ほかは本当の失敗なので止める
                    raise
                continue
    return None, False


OFL_BODY_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/bungee/OFL.txt"


def license_text(lic, folder, lic_file):
    """フォントのライセンスの文。google/fonts のフォルダに文のファイルがないフォント（M PLUS Rounded 1c など）は、
    METADATA.pb の著作権の行と、OFL 1.1 の本文（ほかの OFL のフォントの OFL.txt から）を組み合わせて作る"""
    base = f"https://raw.githubusercontent.com/google/fonts/main/{lic}/{folder}"
    try:
        with open_retry(f"{base}/{lic_file}") as r:
            return r.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        if e.code != 404 or lic != "ofl":
            raise
    with open_retry(f"{base}/METADATA.pb") as r:
        meta = r.read().decode("utf-8", errors="replace")
    rights = list(dict.fromkeys(re.findall(r'copyright:\s*"([^"]+)"', meta)))
    with open_retry(OFL_BODY_URL) as r:
        body = r.read().decode("utf-8", errors="replace")
    i = body.find("This Font Software is licensed under the SIL Open Font License")
    if i < 0 or not rights:
        fail(f"{folder} のライセンスの文を作れません")
    say(f"ライセンスの文: {folder} は METADATA.pb の著作権＋OFL 1.1 の本文で作った")
    return "\n".join(rights) + "\n\n" + body[i:]


def localize_fonts(html, game_dir):
    links = GF_LINK.findall(html)
    if not links:
        return html
    from fontTools import subset
    from fontTools.ttLib import TTFont

    text_chars = {ord(c) for c in html if ord(c) > 0x7F}
    codepoints = set(range(0x20, 0x7F)) | set(range(0xA0, 0x180)) | set(range(0x2000, 0x2070)) \
        | set(range(0x3000, 0x3100)) | set(range(0xFF01, 0xFF5F)) | text_chars
    faces = []
    cache = ROOT / "build" / "_fonts"
    (game_dir / "fonts").mkdir(exist_ok=True)
    for url in links:
        for family, weights in parse_google_fonts(url):
            for w in weights:
                path, variable = download_font(family, w, cache)
                if not path:
                    fail(f"フォント {family} {w} を google/fonts で見つけられません")
                font = TTFont(path)
                if variable:
                    from fontTools.varLib import instancer
                    font = instancer.instantiateVariableFont(font, {"wght": w})
                opts = subset.Options()
                opts.layout_features = ["*"]
                opts.name_IDs = ["*"]
                opts.name_languages = ["*"]
                opts.notdef_outline = True
                opts.hinting = False
                sub = subset.Subsetter(opts)
                sub.populate(unicodes=codepoints)
                sub.subset(font)
                out_name = f"{family.replace(' ', '')}-{w}.ttf"
                font.save(game_dir / "fonts" / out_name)
                kb = (game_dir / "fonts" / out_name).stat().st_size // 1024
                # フォントのライセンスの文もいっしょに入れる（OFL は配るときに文を添える決まり）
                lic = path.name.split("-", 1)[0]
                lic_file = {"ofl": "OFL.txt", "apache": "LICENSE.txt", "ufl": "UFL.txt"}[lic]
                lic_dest = game_dir / "fonts" / f"{family.replace(' ', '')}-{lic_file}"
                if not lic_dest.exists():
                    folder = family.lower().replace(" ", "")
                    lic_dest.write_text(license_text(lic, folder, lic_file), encoding="utf-8")
                faces.append(f'@font-face{{font-family:"{family}";font-style:normal;font-weight:{w};'
                             f'font-display:swap;src:url("fonts/{out_name}") format("truetype")}}')
                say(f"フォント同梱: {family} {w}（{kb} KB）")
    html = GF_PRECONNECT.sub("", html)
    html = GF_LINK.sub(lambda m: "<style>" + "".join(faces) + "</style>\n" if faces else "", html, count=1)
    html = GF_LINK.sub("", html)
    return html


def inject_skin(html, cfg, game_dir):
    """app.json の skin があれば、skins/<名前>/skin.json の中身を window.APP_SKIN でゲームに渡す
    （アプリの中のページはファイルなので、ゲームが skin.json を fetch で読めないため）"""
    name = cfg.get("skin")
    if not name:
        return html
    if not re.fullmatch(r"[a-z0-9-]{1,24}", name):
        fail(f"skin の名前に使えない文字があります: {name}")
    skin_json = game_dir / "skins" / name / "skin.json"
    if not skin_json.exists():
        fail(f"skins/{name}/skin.json がありません（app.json の game.extra に skins/{name} を入れる）")
    data = json.dumps({"name": name, "cfg": json.loads(skin_json.read_text(encoding="utf-8"))}, ensure_ascii=False)
    if "<head>" not in html:
        fail("ゲームの HTML に <head> がありません")
    say(f"スキン: {name}")
    return html.replace("<head>", f"<head>\n<script>window.APP_SKIN={data};</script>", 1)


# ---------------------------------------------------------------- 3. オフラインの点検
ONLINE_PATTERNS = [
    (r'<(?:script|img|audio|video|source|iframe|embed|track|object)\b[^>]*\b(?:src|data)\s*=\s*["\']?(?:https?:)?//', "src"),
    (r'<link\b[^>]*\bhref\s*=\s*["\']?(?:https?:)?//', "link"),
    (r'url\(\s*["\']?(?:https?:)?//', "CSS url()"),
    (r'@import\s+(?:url\()?\s*["\']?(?:https?:)?//', "@import"),
    (r'\bfetch\(\s*["\'`](?:https?:)?//', "fetch"),
    (r'\.open\(\s*["\'][A-Za-z]+["\']\s*,\s*["\'`](?:https?:)?//', "XMLHttpRequest"),
    (r'\bimport\(\s*["\'`](?:https?:)?//', "import()"),
]


def offline_check(game_dir, allowed):
    problems = []
    for f in game_dir.rglob("*"):
        if f.suffix.lower() not in (".html", ".htm", ".js", ".css", ".json"):
            continue
        text = f.read_text(encoding="utf-8", errors="ignore")
        for pat, kind in ONLINE_PATTERNS:
            for m in re.finditer(pat, text, re.I):
                snippet = text[m.start():m.end() + 60].split("\n")[0]
                if not any(a in snippet for a in allowed):
                    problems.append(f"{f.name}: {kind}: {snippet[:120]}")
    links = len(re.findall(r'<a\b[^>]*href=["\']https?://', (game_dir / "index.html").read_text(encoding="utf-8")))
    if problems:
        for p in problems:
            print(f"::error::ネットにつなぐ読み込み {p}")
        fail("オフラインで動かない読み込みがあります（app.json の allowOnline で許可もできます）")
    say(f"オフラインの点検: OK（外へのリンク {links} 個は Safari で開く）")


# ---------------------------------------------------------------- 4. Xcode プロジェクト
def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def localized_name(cfg, lang):
    names = cfg["name"]
    return names.get(lang) or names.get(lang.split("-")[0]) or names["en"]


def leaderboard_id(cfg):
    """app.json の gameCenter.leaderboard（なければ空）。App Store Connect のリーダーボードの ID と同じ"""
    lb = (cfg.get("gameCenter") or {}).get("leaderboard", "")
    if lb and not re.fullmatch(r"[A-Za-z0-9_.]{1,100}", lb):
        fail("gameCenter.leaderboard は英数字・_・. で 100 文字まで")
    return lb


GAMECENTER_SRC = "docs/kobo/gamecenter.json"   # ゲームのリポジトリの中の場所（claude/gamecenter-spec.md）


def game_center(app, cfg, out):
    """Game Center の設定をまとめる。{"leaderboard": ID か "", "enabled": bool, "file": 写した gamecenter.json か ""}
    ゲームに docs/kobo/gamecenter.json があれば点検して build/<app>/gamecenter/ に写す（バッジの絵も同じ相対パスで）。
    app.json の gameCenter.leaderboard だけのアプリ（race・hiragana-balance の前の形）も今までどおり動く"""
    sys.path.insert(0, str(ROOT / "scripts"))
    import gamecenter
    app_lb = leaderboard_id(cfg)
    src = ROOT / "build" / "_src" / app / GAMECENTER_SRC
    if not src.exists():
        return {"leaderboard": app_lb, "enabled": bool(app_lb), "file": "", "achievements": 0}
    try:
        gc = gamecenter.load(src, app_lb)
    except gamecenter.GameCenterError as e:
        for p in e.problems:
            print(f"::error::{GAMECENTER_SRC}: {p}", flush=True)
        fail(f"ゲームの {GAMECENTER_SRC} にまちがいがあります（python3 scripts/gamecenter.py <パス> で同じ点検）")
    dest = out / "gamecenter"
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest / "gamecenter.json")
    for a in gc["achievements"]:
        rel = a["image"].relative_to(src.parent)
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(a["image"], dest / rel)
    # プライバシーポリシー（docs/<app>/privacy.html・scripts/pages.py が作る）に Game Center の節があるか
    pol = ROOT / "docs" / app / "privacy.html"
    if pol.exists():
        text = pol.read_text(encoding="utf-8")
        if "Game Center" not in text or (gc["achievements"] and "achievements" not in text):
            fail(f"docs/{app}/privacy.html に Game Center の{'実績の' if gc['achievements'] else ''}文がありません"
                 "（python3 scripts/pages.py で作りなおしてコミット）")
    say(gamecenter.summary(gc))
    lb = (gc["leaderboard"] or {}).get("id") or app_lb
    return {"leaderboard": lb, "enabled": True, "file": str((dest / "gamecenter.json").relative_to(ROOT)),
            "achievements": len(gc["achievements"])}


def content_rights(cfg):
    """app.json の store.thirdPartyContent → App Store Connect の「コンテンツの権利」（なければ空＝送らない）"""
    v = (cfg.get("store") or {}).get("thirdPartyContent")
    if v is None:
        return ""
    if not isinstance(v, bool):
        fail("store.thirdPartyContent は true か false")
    return "USES_THIRD_PARTY_CONTENT" if v else "DOES_NOT_USE_THIRD_PARTY_CONTENT"


# ごほうび動画の広告（app.json の ads・shell/Sources/GameAds.swift）。版はぴったり固定する
ADS_TEST = {"appId": "ca-app-pub-3940256099942544~1458002511",      # Google のテスト用の番号（だれでも使える）
            "rewarded": "ca-app-pub-3940256099942544/1712485313"}
ADS_PACKAGES = {
    "GoogleMobileAds": {"url": "https://github.com/googleads/swift-package-manager-google-mobile-ads.git",
                        "exactVersion": "13.13.0"},
    # 同意の確かめ（UMP）。上の部品がいっしょに連れてくる物と同じ。版が勝手に上がらないように、こちらでも固定する
    "GoogleUserMessagingPlatform": {
        "url": "https://github.com/googleads/swift-package-manager-google-user-messaging-platform.git",
        "exactVersion": "3.1.0"}}
ADS_SKADNETWORK = ROOT / "scripts" / "ads_skadnetwork.json"


def ads_id(ads, key, sep, what):
    """ads の番号1つの形を点検する（Google のテスト用の番号は書かせない）"""
    v = ads.get(key)
    if not isinstance(v, str) or not re.fullmatch(r"ca-app-pub-[0-9]{16}" + sep + r"[0-9]{10}", v):
        fail(f"app.json の ads.{key}（{what}）は ca-app-pub-<16けた>{sep}<10けた> の形（いまは {v!r}）")
    if v.startswith("ca-app-pub-3940256099942544"):
        fail(f'app.json の ads.{key} が Google のテスト用の番号です（テストのときは {{"test": true}} と書く）')


def ads_config(cfg, mode=""):
    """app.json の ads を点検して {"appId", "rewarded", "test"} にする（なければ None）。形は
    {"appId": "ca-app-pub-…~…", "rewarded": "ca-app-pub-…/…"} か {"test": true}（テスト用の番号）か
    {"appId": "ca-app-pub-…~…", "test": true}（本物のアプリ ID＋テスト用の枠＝同意の確かめ〔UMP〕を本物の設定でためす）"""
    if "ads" not in cfg:
        return None
    ads = cfg["ads"]
    if not isinstance(ads, dict) or not ads:
        fail('app.json の ads は {"appId": …, "rewarded": …} か {"test": true}（使わないアプリは ads ごと書かない）')
    unknown = sorted(set(ads) - {"appId", "rewarded", "test"})
    if unknown:
        fail(f"app.json の ads に知らない項目: {', '.join(unknown)}（使えるのは appId・rewarded・test）")
    if "test" in ads:
        if ads["test"] is not True:
            fail("app.json の ads.test は true だけ（本物の番号を使うときは test を消す）")
        if "rewarded" in ads:
            fail("app.json の ads に test と本物の番号がいっしょに入っています（test といっしょに書けるのは appId だけ）")
        if mode in ("store", "review"):
            fail(f"テスト用の広告のまま審査に出せない（mode {mode}）。app.json の ads を本物の番号にしてから")
        if "appId" in ads:   # 本物のアプリ ID＋テスト用の枠（出る広告はテスト用・同意の確かめは本物のアプリの設定）
            ads_id(ads, "appId", "~", "アプリ ID")
            return {"appId": ads["appId"], "rewarded": ADS_TEST["rewarded"], "test": True}
        return {**ADS_TEST, "test": True}
    for key, sep, what in (("appId", "~", "アプリ ID"), ("rewarded", "/", "リワードの枠")):
        ads_id(ads, key, sep, what)
    if ads["appId"].split("~")[0] != ads["rewarded"].split("/")[0]:
        fail("app.json の ads の appId と rewarded が、ちがうアカウントの番号です")
    return {"appId": ads["appId"], "rewarded": ads["rewarded"], "test": False}


def add_ads(spec, ads):
    """広告の部品（Swift Package）と Info.plist の項目を XcodeGen の設定に足す。追跡の許可（ATT）は出さないので、
    NSUserTrackingUsageDescription は入れない"""
    target = spec["targets"]["App"]
    target["info"]["properties"].update({
        "GADApplicationIdentifier": ads["appId"],
        "GameAds": True,
        "GameAdRewarded": ads["rewarded"],
        "SKAdNetworkItems": [{"SKAdNetworkIdentifier": x}
                             for x in json.loads(ADS_SKADNETWORK.read_text(encoding="utf-8"))["ids"]]})
    spec["packages"] = ADS_PACKAGES
    target["dependencies"] = [{"package": name} for name in ADS_PACKAGES]
    target["settings"]["base"]["OTHER_LDFLAGS"] = ["$(inherited)", "-ObjC"]   # Google の見本と同じ
    say(f"ごほうび動画の広告: {('テスト用の枠＋本物のアプリ ID（審査には出せない）' if ads['appId'] != ADS_TEST['appId'] else 'テスト用の番号（審査には出せない）') if ads['test'] else ads['rewarded']}"
        f"・Google Mobile Ads {ADS_PACKAGES['GoogleMobileAds']['exactVersion']}")


def make_project(app, cfg, proj, build_number, gc=None, ads=None):
    shutil.copytree(ROOT / "shell" / "Sources", proj / "Sources")
    shutil.copy2(ROOT / "shell" / "PrivacyInfo.xcprivacy", proj / "PrivacyInfo.xcprivacy")

    # アイコン（透明なしの 1024px が必須）と色
    from PIL import Image
    assets = proj / "Assets.xcassets"
    write_json(assets / "Contents.json", {"info": {"author": "xcode", "version": 1}})
    icon = Image.open(ROOT / "apps" / app / cfg.get("icon", "icon.png"))
    bg = hex_to_rgb(cfg.get("background", "#FFFFFF"))
    if icon.mode in ("RGBA", "LA", "P"):
        icon = icon.convert("RGBA")
        flat = Image.new("RGB", icon.size, bg)
        flat.paste(icon, mask=icon.getchannel("A"))
        icon = flat
    icon = icon.convert("RGB").resize((1024, 1024), Image.LANCZOS)
    (assets / "AppIcon.appiconset").mkdir(parents=True)
    icon.save(assets / "AppIcon.appiconset" / "icon-1024.png")
    write_json(assets / "AppIcon.appiconset" / "Contents.json", {
        "images": [{"filename": "icon-1024.png", "idiom": "universal", "platform": "ios", "size": "1024x1024"}],
        "info": {"author": "xcode", "version": 1}})
    r, g, b = bg
    write_json(assets / "GameBackground.colorset" / "Contents.json", {
        "colors": [{"idiom": "universal", "color": {"color-space": "srgb", "components": {
            "red": f"0x{r:02X}", "green": f"0x{g:02X}", "blue": f"0x{b:02X}", "alpha": "1.000"}}}],
        "info": {"author": "xcode", "version": 1}})

    # ホーム画面の名前を言語ごとに（App Store の「言語」の欄にも出る）
    langs = cfg.get("languages", ["en"])
    for lang in langs:
        name = localized_name(cfg, lang).replace('"', '\\"')
        f = proj / "Resources" / f"{lang}.lproj" / "InfoPlist.strings"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(f'"CFBundleDisplayName" = "{name}";\n"CFBundleName" = "{name}";\n', encoding="utf-8")

    devices = cfg.get("devices", ["iphone", "ipad"])
    family = ",".join(x for x, d in (("1", "iphone"), ("2", "ipad")) if d in devices)
    iphone_orient = {"portrait": ["UIInterfaceOrientationPortrait"],
                     "landscape": ["UIInterfaceOrientationLandscapeLeft", "UIInterfaceOrientationLandscapeRight"],
                     "all": ALL_ORIENTATIONS[:1] + ALL_ORIENTATIONS[2:]}[cfg.get("iphoneOrientation", "portrait")]
    min_ios = cfg.get("minIOS", "16.0")
    product = re.sub(r"[^A-Za-z0-9]", "", cfg["name"]["en"]) or "Game"
    bundle_id = cfg["bundleId"]

    info = {
        "CFBundleDevelopmentRegion": "en",
        "CFBundleDisplayName": cfg["name"]["en"],
        "CFBundleExecutable": "$(EXECUTABLE_NAME)",
        "CFBundleIdentifier": "$(PRODUCT_BUNDLE_IDENTIFIER)",
        "CFBundleInfoDictionaryVersion": "6.0",
        "CFBundleName": "$(PRODUCT_NAME)",
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": "$(MARKETING_VERSION)",
        "CFBundleVersion": "$(CURRENT_PROJECT_VERSION)",
        "CFBundleLocalizations": langs,
        "LSRequiresIPhoneOS": True,
        "LSApplicationCategoryType": cfg.get("category", "public.app-category.games"),
        "ITSAppUsesNonExemptEncryption": False,
        "UILaunchScreen": {"UIColorName": "GameBackground"},
        "UIStatusBarHidden": True,
        "UIViewControllerBasedStatusBarAppearance": False,
        "UIApplicationSceneManifest": {"UIApplicationSupportsMultipleScenes": False},
        "UISupportedInterfaceOrientations": iphone_orient,
        "UISupportedInterfaceOrientations~ipad": ALL_ORIENTATIONS,
        "GameEntry": "Game/index.html",
        "GameLangGlobals": cfg.get("langGlobals", []),
        "GameSafeArea": cfg.get("safeArea", "respect"),
    }
    # zoom "page"（ふつう）：iPad のように広い画面では、アプリが fitSize に合わせてページを拡大する（pageZoom）
    # zoom "game"：ゲームが自分で大きさを合わせる（APP_PLATFORM='ios' を見る）。アプリはページを拡大しない
    # zoom "none"：拡大しない（12/3〜 シップ・PATH・チェイス・いも工場。iPadOS 27.2 の iPad Air で pageZoom が
    #   ページを作りなおさずに 1.3 倍に引きのばし、下のボタンが画面の外に出た＝12/2 シップ 1.1 の 2.1(a)）
    if cfg.get("zoom", "page") not in ("page", "game", "none"):
        sys.exit(f"app.json の zoom は page・game・none のどれか（いまは {cfg.get('zoom')!r}）")
    if cfg.get("fitSize") and cfg.get("zoom", "page") == "page":
        info["GameFitSize"] = cfg["fitSize"]
    # ゲームから呼べる関数（shell/Sources/GameBridge.swift）：Game Center のリーダーボードと、共有の文に足すストアの URL。
    # GameCenter＝Game Center を使う（ランキングがなく実績だけのアプリも。APP_ACHIEVE・APP_ACHIEVEMENTS）
    gc = gc or {"leaderboard": leaderboard_id(cfg), "enabled": bool(leaderboard_id(cfg))}
    info["GameLeaderboardID"] = gc["leaderboard"]
    info["GameCenter"] = gc["enabled"]
    info["GameStoreURL"] = cfg.get("storeUrl", "")
    # origin "scheme"：ゲームを file:// ではなく kobo://localhost/ で開く（fetch で曲や声を読むゲーム。shell/Sources/GameSchemeHandler.swift）。
    # セーブ（localStorage）の場所が変わるので、出したあとのアプリで切りかえない。項目がないアプリは今までどおり file://
    if cfg.get("origin", "file") == "scheme":
        info["GameOrigin"] = "scheme"
    elif cfg.get("origin", "file") != "file":
        fail(f"app.json の origin は \"file\" か \"scheme\"（いまは {cfg.get('origin')!r}）")
    # 12/11 むかいの席から（項目がないアプリは今までどおり。Info.plist も変わらない）
    # audio "playback"：消音スイッチでも鳴る（ふつうは "ambient"＝消音スイッチに従う）。backgroundAudio：裏でも鳴らせる
    # （UIBackgroundModes audio。審査で「裏で鳴らさないのに audio」と戻されないよう、審査のメモに鳴らし方を書く）
    audio = cfg.get("audio", "ambient")
    if audio not in ("ambient", "playback"):
        fail(f"app.json の audio は \"ambient\" か \"playback\"（いまは {audio!r}）")
    if audio != "ambient":
        info["GameAudio"] = audio
    if cfg.get("backgroundAudio"):
        if audio != "playback":
            fail("app.json の backgroundAudio は audio が \"playback\" のときだけ（ambient は裏で鳴らない）")
        info["UIBackgroundModes"] = ["audio"]
        notes.append("裏でも音を鳴らす（UIBackgroundModes audio）：審査のメモに鳴らし方を書く")
    # notifications：window.APP_NOTIFY_SET（先の通知の予約）／keepAwake：window.APP_KEEP_AWAKE（画面を消さない）
    for key, plist_key in (("notifications", "GameNotify"), ("keepAwake", "GameKeepAwake")):
        if key in cfg and not isinstance(cfg[key], bool):
            fail(f"app.json の {key} は true か false")
        if cfg.get(key):
            info[plist_key] = True
    # shareImage：window.APP_SHARE_IMAGE（絵つきの共有・12/15 星屑テラリウム）。共有メニューの「画像を保存」で
    # 落ちないように、写真に足すときの説明（NSPhotoLibraryAddUsageDescription）も入れる。項目がないアプリは今までどおり
    if "shareImage" in cfg and not isinstance(cfg["shareImage"], bool):
        fail("app.json の shareImage は true か false")
    if cfg.get("shareImage"):
        info["GameShareImage"] = True
        info["NSPhotoLibraryAddUsageDescription"] = "写した絵を写真に保存するときに使います。"
    # minWindowWidth：iPad で窓を細くしたときの最小の幅（ポイント。12/12 むかいの席）
    if "minWindowWidth" in cfg:
        mw = cfg["minWindowWidth"]
        if isinstance(mw, bool) or not isinstance(mw, (int, float)) or not 320 <= mw <= 1000:
            fail(f"app.json の minWindowWidth は 320〜1000 の数（いまは {mw!r}）")
        info["GameMinWindowWidth"] = mw
    # launchGuard：起動の守り（12/17 むかいの席が「起動のあと落ちた」で戻された）。窓の最小の幅は iPad だけ・
    # ホーム画面からもどったときの点検は読みこみが終わってから・ページの処理が落ちたときの開きなおしに上限。
    # 項目がないアプリは今までどおり（Info.plist も動きも変わらない）
    if "launchGuard" in cfg and not isinstance(cfg["launchGuard"], bool):
        fail("app.json の launchGuard は true か false")
    if cfg.get("launchGuard"):
        info["GameLaunchGuard"] = True

    spec = {
        "name": "App",
        "options": {"deploymentTarget": {"iOS": min_ios}, "developmentLanguage": "en",
                    "createIntermediateGroups": True},
        "settings": {"base": {"MARKETING_VERSION": cfg["version"], "CURRENT_PROJECT_VERSION": str(build_number),
                              "SWIFT_VERSION": "5.0", "LOCALIZATION_PREFERS_STRING_CATALOGS": "NO"}},
        "targets": {
            "App": {
                "type": "application", "platform": "iOS", "deploymentTarget": min_ios,
                "sources": [{"path": "Sources"},
                            {"path": "Game", "type": "folder", "buildPhase": "resources"},
                            {"path": "Resources"},
                            {"path": "Assets.xcassets"},
                            {"path": "PrivacyInfo.xcprivacy", "buildPhase": "resources"}],
                "info": {"path": "Info.plist", "properties": info},
                **({"entitlements": {"path": "App.entitlements",
                                     "properties": {"com.apple.developer.game-center": True}}} if gc["enabled"] else {}),
                "settings": {"base": {
                    "PRODUCT_BUNDLE_IDENTIFIER": bundle_id, "PRODUCT_NAME": product,
                    "TARGETED_DEVICE_FAMILY": family, "ASSETCATALOG_COMPILER_APPICON_NAME": "AppIcon",
                    "CODE_SIGN_STYLE": "Automatic", "ENABLE_PREVIEWS": "NO",
                    "SUPPORTS_MACCATALYST": "NO", "SUPPORTS_MAC_DESIGNED_FOR_IPHONE_IPAD": "NO",
                    "SUPPORTS_XR_DESIGNED_FOR_IPHONE_IPAD": "NO"}},
            },
        },
        "schemes": {"App": {"build": {"targets": {"App": "all"}}, "archive": {"config": "Release"}}},
    }
    if ads:
        add_ads(spec, ads)
    write_json(proj / "project.json", spec)
    return product


# ---------------------------------------------------------------- 5. ストアの文
def make_metadata(app, cfg, out):
    meta = out / "fastlane" / "metadata"
    store = ROOT / "apps" / app / "store"
    pages_file = ROOT / "apps" / app / "pages.json"
    pages = json.loads(pages_file.read_text(encoding="utf-8")) if pages_file.exists() else {}
    for loc_dir in sorted(p for p in store.iterdir() if p.is_dir()):
        dest = meta / loc_dir.name
        dest.mkdir(parents=True, exist_ok=True)
        for f in loc_dir.glob("*.txt"):
            text = f.read_text(encoding="utf-8").strip()
            limit = STORE_LIMITS.get(f.name)
            if limit and len(text) > limit:
                fail(f"{loc_dir.name}/{f.name} が {len(text)} 文字です（上限 {limit}）")
            if f.name == "keywords.txt" and (" ," in text or ", " in text):
                fail(f"{loc_dir.name}/keywords.txt はカンマのまわりに空白を入れない")
            import gamecenter   # App Store Connect が受けつけない字（11/27 説明の 🥔 🚓 で deliver が止まった）
            bad = gamecenter.apple_bad_chars(text)
            if bad:
                fail(f"{loc_dir.name}/{f.name} に App Store Connect が受けつけない字 {' '.join(bad)}（絵文字・★ などの記号は使わない）")
            (dest / f.name).write_text(text + "\n", encoding="utf-8")
        page_lang = "ja" if loc_dir.name.startswith("ja") else "en"
        (dest / "privacy_url.txt").write_text(f"{PAGES_BASE}/{app}/privacy.html#{page_lang}\n", encoding="utf-8")
        (dest / "support_url.txt").write_text(f"{PAGES_BASE}/{app}/#{page_lang}\n", encoding="utf-8")
        # マーケティング URL＝工房のページ。AdMob はこのドメインの直下の app-ads.txt を見る（asobi-talk.com/app-ads.txt）
        if pages.get("workshopUrl"):
            (dest / "marketing_url.txt").write_text(pages["workshopUrl"] + "\n", encoding="utf-8")
    s = cfg.get("store", {})
    (meta / "copyright.txt").write_text(s.get("copyright", "") + "\n", encoding="utf-8")
    # App Store のカテゴリ（ゲームでないアプリも。12/11 むかいの席は仕事効率化＋ライフスタイル）
    cats = {"BOOKS", "BUSINESS", "DEVELOPER_TOOLS", "EDUCATION", "ENTERTAINMENT", "FINANCE", "FOOD_AND_DRINK", "GAMES",
            "GRAPHICS_AND_DESIGN", "HEALTH_AND_FITNESS", "LIFESTYLE", "MAGAZINES_AND_NEWSPAPERS", "MEDICAL", "MUSIC",
            "NAVIGATION", "NEWS", "PHOTO_AND_VIDEO", "PRODUCTIVITY", "REFERENCE", "SHOPPING", "SOCIAL_NETWORKING",
            "SPORTS", "TRAVEL", "UTILITIES", "WEATHER"}
    primary = s.get("primaryCategory", "GAMES")
    second = s.get("secondaryCategory", "")
    for label, c in (("primaryCategory", primary), ("secondaryCategory", second)):
        if c and c not in cats:
            fail(f"store.{label} に App Store にないカテゴリ: {c}（使えるのは {', '.join(sorted(cats))}）")
    if second and second == primary:
        fail("store.secondaryCategory が primaryCategory と同じです")
    (meta / "primary_category.txt").write_text(primary + "\n", encoding="utf-8")
    if second:
        (meta / "secondary_category.txt").write_text(second + "\n", encoding="utf-8")
    subs = s.get("subcategories", [])
    if subs and primary != "GAMES":
        fail("store.subcategories（GAMES_〜）は primaryCategory が GAMES のときだけ")
    # App Store Connect のゲームのサブカテゴリ（GAMES_ARCADE などはない。11/25 ぜんぶのせシップの store が止まった）
    games_subs = {"GAMES_ACTION", "GAMES_ADVENTURE", "GAMES_BOARD", "GAMES_CARD", "GAMES_CASINO", "GAMES_CASUAL",
                  "GAMES_FAMILY", "GAMES_MUSIC", "GAMES_PUZZLE", "GAMES_RACING", "GAMES_ROLE_PLAYING",
                  "GAMES_SIMULATION", "GAMES_SPORTS", "GAMES_STRATEGY", "GAMES_TRIVIA", "GAMES_WORD"}
    bad = [x for x in subs if x.startswith("GAMES") and x not in games_subs]
    if bad:
        fail(f"store.subcategories に App Store にないサブカテゴリ: {', '.join(bad)}（使えるのは {', '.join(sorted(games_subs))}）")
    for i, key in enumerate(["primary_first_sub_category.txt", "primary_second_sub_category.txt"]):
        if i < len(subs):
            (meta / key).write_text(subs[i] + "\n", encoding="utf-8")
    say(f"ストアの文: {', '.join(sorted(p.name for p in meta.iterdir() if p.is_dir()))}")


# ----------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("app")
    ap.add_argument("--ref", default="")
    ap.add_argument("--build-number", default="1")
    ap.add_argument("--mode", default="", help="ios.yml の mode。store・review ではテスト用の広告を止める")
    a = ap.parse_args()

    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", a.app):
        fail("アプリの名前は apps/ の中のフォルダ名（英小文字・数字・-）")
    cfg_path = ROOT / "apps" / a.app / "app.json"
    if not cfg_path.exists():
        fail(f"{cfg_path} がありません")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    ref = a.ref or cfg["game"]["ref"]
    ads = ads_config(cfg, a.mode)

    out = ROOT / "build" / a.app
    shutil.rmtree(out, ignore_errors=True)
    proj = out / "project"
    game_dir = proj / "Game"

    sha = fetch_game(a.app, cfg, ref, game_dir)
    index = game_dir / "index.html"
    html = index.read_text(encoding="utf-8")
    html = localize_fonts(html, game_dir)
    html = inject_skin(html, cfg, game_dir)
    index.write_text(html, encoding="utf-8")
    offline_check(game_dir, cfg.get("allowOnline", []))
    gc = game_center(a.app, cfg, out)
    product = make_project(a.app, cfg, proj, a.build_number, gc, ads)
    make_metadata(a.app, cfg, out)

    env = {"BUNDLE_ID": cfg["bundleId"], "APP_VERSION": cfg["version"], "PRODUCT_NAME": product,
           "GAME_SHA": sha, "APP_NAME_EN": cfg["name"]["en"], "LEADERBOARD_ID": gc["leaderboard"],
           "GAMECENTER_JSON": gc["file"], "CONTENT_RIGHTS": content_rights(cfg)}
    (out / "app.env").write_text("".join(f"{k}={shlex.quote(v)}\n" for k, v in env.items()), encoding="utf-8")
    if os.environ.get("GITHUB_ENV"):
        with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as f:
            f.write("".join(f"{k}={v}\n" for k, v in env.items()))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(f"### {cfg['name']['ja'] if 'ja' in cfg['name'] else cfg['name']['en']} {cfg['version']}\n")
            f.write("".join(f"- {n}\n" for n in notes))
    say(f"できあがり: build/{a.app}/project（{cfg['bundleId']} {cfg['version']} ビルド {a.build_number}）")


if __name__ == "__main__":
    main()
