#!/usr/bin/env python3
"""App Store に載せるページ（サポートとプライバシーポリシー）を docs/ に作る。GitHub Pages（main の /docs）で公開。

  python3 scripts/pages.py

apps/<app>/app.json と apps/<app>/pages.json から、アプリごとに
  docs/<app>/index.html    … サポート（App Store の「サポート URL」）
  docs/<app>/privacy.html  … プライバシーポリシー
を日本語と英語で1ページずつ作る。アプリを足したら動かして、docs/ もコミットする。
Game Center を使うアプリ（app.json の gameCenter か、ゲームの game.ref の docs/kobo/gamecenter.json）は、
プライバシーポリシーに Game Center の節を入れる（gamecenter.json は GitHub から読む。game.ref を上げたら動かしなおす）。

オンライン対戦のあるゲーム（ゲームの game.ref の docs/kobo/online.json）は、
  docs/<app>/terms.html    … 利用規約（新しく）
を作り、プライバシーポリシーのはじめの文とオンライン対戦の節を online.json の文にする（形は README の「ページ」）。
ごほうび動画の広告があるアプリ（app.json の ads）は、プライバシーポリシーに広告の節を入れる。
App Store に出す前のゲームは、app.json を置かずに pages.json の "web" に名前・game・privacy を書く（ページだけ。
ビルドの check は app.json のあるアプリだけ）。pages.json の "online": true で online.json がまだないときは、そのゲームのページは作らない。
"""
import html
import json
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
FORM = ("https://docs.google.com/forms/d/e/1FAIpQLSdAYN3cjrLkbbFywxHmCS7bqLFtDN0VmlO3NuTVPqKpaFj6Dg/viewform"
        "?usp=pp_url&entry.1872798598=" + urllib.parse.quote("あそびトーク"))
MAKER = {"ja": "はんぺん（あそびトーク ゲーム工房）", "en": "Hanpen (asobi-talk Game Workshop)"}

CSS = """
:root{--ink:#26282b;--sub:#5d6166;--line:#d9dcd6;--paper:#fbfbf8;--link:#1f4e8c}
@media (prefers-color-scheme:dark){:root{--ink:#e8e8e4;--sub:#a9ada8;--line:#3a3d40;--paper:#17191b;--link:#8db4ea}}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.75 -apple-system,BlinkMacSystemFont,"Hiragino Sans","Noto Sans JP","Segoe UI",sans-serif;-webkit-text-size-adjust:100%}
main{max-width:1040px;margin:0 auto;padding:20px 16px 48px}
a{color:var(--link)}
header{display:flex;align-items:center;gap:14px;padding-bottom:14px;border-bottom:1px solid var(--line)}
header img{width:64px;height:64px;border-radius:14px;flex:none}
header h1{font-size:22px;line-height:1.3;margin:0}
header p{margin:2px 0 0;color:var(--sub);font-size:14px}
nav{font-size:14px;margin:10px 0 0}
nav a{margin-right:14px}
section{padding:18px 0 6px;border-bottom:1px solid var(--line)}
h2{font-size:18px;margin:0 0 6px}
h3{font-size:15px;margin:16px 0 2px}
p,li{margin:0 0 10px}
ul{padding-left:1.2em}
.cols{display:grid;gap:0 40px}
@media (min-width:960px){.cols{grid-template-columns:1fr 1fr}.cols>section{border-bottom:0}}
footer{margin-top:18px;font-size:13px;color:var(--sub)}
"""


def esc(s):
    return html.escape(s, quote=True)


def page(lang_title, body, title, desc, icon=True):
    return f"""<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
{'<link rel="icon" href="icon.png">' if icon else ''}
<style>{CSS}</style>
</head>
<body>
<main>
{body}
</main>
</body>
</html>
"""


def header(cfg, sub):
    img = '<img src="icon.png" width="64" height="64" alt="">' if cfg.get("_icon", True) else ""
    return (f'<header>{img}'
            f'<div><h1>{esc(cfg["name"]["ja"])}'
            + ("" if cfg["name"]["en"] == cfg["name"]["ja"] else f' <span lang="en">/ {esc(cfg["name"]["en"])}</span>')
            + '</h1>'
            f'<p>{esc(sub)}</p></div></header>'
            '<nav><a href="#ja">日本語</a><a href="#en" lang="en">English</a></nav>')


def support(app, cfg, pg, online=None):
    web_only = cfg.get("_web", False)   # App Store に出す前（ページだけ）
    parts = [header(cfg, "サポート / Support")]
    for lang in ("ja", "en"):
        faq = "".join(f"<h3>{esc(q)}</h3><p>{esc(a)}</p>" for q, a in pg["faq"][lang])
        if lang == "ja":
            what = "ゲームの名前と、使っている機種・ブラウザ" if web_only else "アプリの名前と、使っている機種・iOS のバージョン"
            contact = (f"<p>不具合やご意見は、お問い合わせフォームから送ってください。{what}を書いてもらえると、早く直せます。</p>"
                       f'<p><a href="{esc(FORM)}">お問い合わせフォーム</a></p>')
            web = "ブラウザ版は" if pg.get("browserVersion", True) else "ほかのゲームは"   # ブラウザ版がまだ工房にないアプリは false
            if web_only and pg.get("browserVersion", True):   # 工房に出る前は「ほかのゲームは」のまま
                web = ""
            maker = (f'<p>作った人：{esc(MAKER["ja"])}。{web}<a href="{esc(pg["workshopUrl"])}">ゲーム工房</a>で遊べます。</p>'
                     '<p><a href="privacy.html#ja">プライバシーポリシー</a>'
                     + ('　<a href="terms.html#ja">利用規約</a>' if online else "") + '</p>')
            h = ("このゲームについて" if web_only else "このアプリについて", "お問い合わせ", "よくある質問")
        else:
            contact = ("<p>To report a problem or send feedback, please use the contact form. The form is in Japanese, but you can write in English. "
                       + ("Telling us the game name, your device and browser" if web_only else "Telling us the app name, your device and iOS version")
                       + " helps us fix things faster.</p>"
                       f'<p><a href="{esc(FORM)}">Contact form</a></p>')
            web = ("You can also play it in a browser at the" if pg.get("browserVersion", True)
                   else "You can find more games at the")
            if web_only and pg.get("browserVersion", True):
                web = "You can play it in a browser at the"
            maker = (f'<p>Made by {esc(MAKER["en"])}. {web} <a href="{esc(pg["workshopUrl"])}">Game Workshop</a>.</p>'
                     '<p><a href="privacy.html#en">Privacy Policy</a>'
                     + (' &nbsp;<a href="terms.html#en">Terms of Use</a>' if online else "") + '</p>')
            h = ("About this game" if web_only else "About this app", "Contact", "FAQ")
        parts.append(
            f'<div class="cols" id="{lang}" lang="{lang}">'
            f'<div><section><h2>{h[0]}</h2><p>{esc(pg["about"][lang])}</p>{maker}</section>'
            f'<section><h2>{h[1]}</h2>{contact}</section></div>'
            f'<section><h2>{h[2]}</h2>{faq}</section></div>')
    desc = f'{cfg["name"]["ja"]}（{"ブラウザ版" if web_only else "iPhone・iPad"}）のサポートとお問い合わせ。'
    return page("", "\n".join(parts), f'{cfg["name"]["ja"]} サポート', desc, icon=bool(cfg.get("_icon", True)))


def game_center_parts(cfg, fetch=None):
    """Game Center で送るもの {"leaderboard", "achievements"} の集合。app.json の gameCenter.leaderboard と、
    ゲームのリポジトリの game.ref の docs/kobo/gamecenter.json（なければ app.json だけ）から"""
    parts = {"leaderboard"} if (cfg.get("gameCenter") or {}).get("leaderboard") else set()
    g = cfg.get("game") or {}
    if not g.get("repo") or not g.get("ref"):
        return parts
    url = f"https://raw.githubusercontent.com/{g['repo']}/{g['ref']}/docs/kobo/gamecenter.json"
    try:
        text = fetch(url) if fetch else urllib.request.urlopen(url, timeout=60).read().decode("utf-8")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return parts
        raise SystemExit(f"{url} を読めません: {e}")
    if text is None:
        return parts
    data = json.loads(text)
    if data.get("leaderboard"):
        parts.add("leaderboard")
    if data.get("achievements"):
        parts.add("achievements")
    return parts


def fetch_kobo(cfg, name, fetch=None):
    """ゲームのリポジトリの game.ref の docs/kobo/<name> の中身（なければ None）"""
    g = cfg.get("game") or {}
    if not g.get("repo") or not g.get("ref"):
        return None
    url = f"https://raw.githubusercontent.com/{g['repo']}/{g['ref']}/docs/kobo/{name}"
    try:
        return fetch(url) if fetch else urllib.request.urlopen(url, timeout=60).read().decode("utf-8")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise SystemExit(f"{url} を読めません: {e}")
    except urllib.error.URLError as e:
        raise SystemExit(f"{url} につながりません: {e}")


def check_online(data):
    """online.json の形を点検して、だめなところの一覧を返す"""
    bad = []
    if not isinstance(data, dict):
        return ["online.json がオブジェクトではありません"]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(data.get("date", ""))):
        bad.append("date（YYYY-MM-DD）がありません")
    for doc in ("privacy", "terms"):
        if not isinstance(data.get(doc), dict):
            bad.append(f"{doc} がありません")
            continue
        for lang in ("ja", "en"):
            part = data[doc].get(lang)
            where = f"{doc}.{lang}"
            if not isinstance(part, dict):
                bad.append(f"{where} がありません")
                continue
            if not isinstance(part.get("intro"), str) or not part["intro"].strip():
                bad.append(f"{where}.intro（はじめの文）がありません")
            secs = part.get("sections")
            if not isinstance(secs, list) or not secs:
                bad.append(f"{where}.sections がありません")
                continue
            for i, sec in enumerate(secs):
                w = f"{where}.sections[{i}]"
                if not isinstance(sec, dict) or not isinstance(sec.get("h"), str) or not sec["h"].strip():
                    bad.append(f"{w}.h（見出し）がありません")
                    continue
                if set(sec) - {"h", "p", "li"}:
                    bad.append(f"{w} に知らない欄 {sorted(set(sec) - {'h', 'p', 'li'})}")
                for k in ("p", "li"):
                    v = sec.get(k, [])
                    if not isinstance(v, list) or not all(isinstance(x, str) and x.strip() for x in v):
                        bad.append(f"{w}.{k} は空でない文字の並びにしてください")
                lines = [x for k in ("p", "li") if isinstance(sec.get(k), list) for x in sec[k] if isinstance(x, str)]
                if not lines:
                    bad.append(f"{w} に p も li もありません")
                if any("<" in x or ">" in x for x in lines + [sec["h"]]):
                    bad.append(f"{w} に < > は使えません（HTML は書かない）")
    return bad


def online_text(cfg, fetch=None):
    """docs/kobo/online.json（利用規約とプライバシーポリシーのオンライン対戦の文）。なければ None"""
    text = fetch_kobo(cfg, "online.json", fetch)
    if text is None:
        return None
    data = json.loads(text)
    bad = check_online(data)
    if bad:
        raise SystemExit("docs/kobo/online.json の形がちがいます：\n- " + "\n- ".join(bad))
    return data


def sections_html(secs):
    out = []
    for sec in secs:
        out.append(f"<h3>{esc(sec['h'])}</h3>")
        out += [f"<p>{esc(x)}</p>" for x in sec.get("p", [])]
        if sec.get("li"):
            out.append("<ul>" + "".join(f"<li>{esc(x)}</li>" for x in sec["li"]) + "</ul>")
    return "\n".join(out) + "\n"


ONLINE_CONTACT = {
    "ja": "オンライン対戦で、通報ボタンでは足りないことや、データを消したいときも、このフォームから送ってください。",
    "en": "Please also use this form for online play concerns that the report button does not cover, or to ask us to delete your data.",
}


def terms(app, cfg, pg, online):
    """利用規約（オンライン対戦のあるゲームだけ）。中身は online.json の terms"""
    date = online["date"]
    t = online["terms"]
    ja = f"""<section id="ja" lang="ja"><h2>利用規約</h2>
<p>{esc(t["ja"]["intro"])}</p>
{sections_html(t["ja"]["sections"])}<h3>お問い合わせ</h3>
<p>{esc(ONLINE_CONTACT["ja"])}</p>
<p><a href="{esc(FORM)}">お問い合わせフォーム</a></p>
<p>運営：{esc(MAKER["ja"])}<br>制定：{esc(date)}</p></section>"""
    en = f"""<section id="en" lang="en"><h2>Terms of Use</h2>
<p>{esc(t["en"]["intro"])}</p>
{sections_html(t["en"]["sections"])}<h3>Contact</h3>
<p>{esc(ONLINE_CONTACT["en"])} The form is in Japanese, but you can write in English.</p>
<p><a href="{esc(FORM)}">Contact form</a></p>
<p>Operator: {esc(MAKER["en"])}<br>Effective: {esc(date)}</p></section>"""
    body = (header(cfg, "利用規約 / Terms of Use") + ja + en
            + '<footer><a href="./">サポート / Support</a>　<a href="privacy.html">プライバシーポリシー / Privacy Policy</a></footer>')
    return page("", body, f'{cfg["name"]["ja"]} 利用規約',
                f'{cfg["name"]["ja"]}の利用規約（オンライン対戦）。', icon=bool(cfg.get("_icon", True)))


# ごほうび動画の広告があるアプリ（app.json の ads）の節
ADS_URL = "https://policies.google.com/technologies/partner-sites"
ADS_JA = ("<h3>広告</h3>\n<p>ごほうびの動画広告に Google AdMob を使います。広告を出すために、端末の広告用でない ID、"
          "IP アドレスからのおおよその場所、見た広告、アプリの使い方と動きの記録が Google に送られます。"
          "追跡の許可は求めず、広告 ID（IDFA）は使いません。</p>\n"
          f'<p>くわしくは、Google のページにあります：<a href="{ADS_URL}">{ADS_URL}</a></p>\n')
ADS_EN = ("<h3>Ads</h3>\n<p>The app uses Google AdMob for rewarded video ads. To show ads, a device identifier that is not the "
          "advertising ID, your approximate location based on your IP address, the ads you viewed, and records of how you use the app "
          "and how it performs are sent to Google. The app does not ask for permission to track you and does not use the "
          "advertising identifier (IDFA).</p>\n"
          f'<p>For details, see Google\'s page: <a href="{ADS_URL}">{ADS_URL}</a></p>\n')
NO_ADS_WORDS = ("広告とトラッキングはありません", "広告はありません", "no ads")


def privacy(app, cfg, pg, gc_parts=None, online=None):
    ads = bool(cfg.get("ads"))
    stored = cfg.get("privacy", {}).get("stored", {})
    date = pg.get("privacyDate", "")
    gc_parts = gc_parts if gc_parts is not None else ({"leaderboard"} if (cfg.get("gameCenter") or {}).get("leaderboard") else set())
    if gc_parts:   # Game Center を使うアプリは、スコアや実績を Apple に送ることを書く
        net_ja = "ゲームは端末の中で動きます。ネットへの通信は、下の Game Center だけです。"
        net_en = "The game runs on your device. Its only connection to the internet is Game Center, described below."
        both = {"leaderboard", "achievements"} <= gc_parts
        if both:
            say_ja = "最高スコアと取った実績を Apple の Game Center に送り、ランキングと実績の画面にのせます。"
            say_en = "your best score and the achievements you earn are sent to Apple's Game Center and shown on the leaderboard and in achievements."
        elif "achievements" in gc_parts:
            say_ja = "取った実績を Apple の Game Center に送り、実績の画面にのせます。"
            say_en = "the achievements you earn are sent to Apple's Game Center and shown in achievements."
        else:
            say_ja = "最高スコアを Apple の Game Center に送り、ランキングにのせます。"
            say_en = "your best score is sent to Apple's Game Center and shown on the leaderboard."
        gc_ja = (f"<h3>Game Center</h3>\n<p>Game Center にサインインしていると、{say_ja}"
                 "サインインしていなければ送りません。Game Center での扱いは Apple のプライバシーポリシーに従います。</p>\n")
        gc_en = (f"<h3>Game Center</h3>\n<p>If you are signed in to Game Center, {say_en} "
                 "Nothing is sent if you are not signed in. Apple's privacy policy applies to Game Center.</p>\n")
    else:
        net_ja, net_en = "ゲームは端末の中だけで動き、ネットへの通信はしません。", "The game runs entirely on your device and does not connect to the internet."
        gc_ja = gc_en = ""
    if online:   # オンライン対戦のあるゲーム：はじめの文とオンライン対戦の節は online.json の文
        date = online["date"]
        op = online["privacy"]
        intro_ja = f'<p>{esc(op["ja"]["intro"])}</p>\n{sections_html(op["ja"]["sections"])}'
        intro_en = f'<p>{esc(op["en"]["intro"])}</p>\n{sections_html(op["en"]["sections"])}'
        kids_ja = kids_en = ""   # 子どもの利用も online.json に書く
        contact_ja, contact_en = ONLINE_CONTACT["ja"], " " + ONLINE_CONTACT["en"]
        keep_ja = "を、この端末に保存します。オンライン対戦で送るものは、上のとおりサーバーにも預けます。端末の分は、アプリやブラウザのデータを消すと消えます。"
        keep_en = (" on this device. What you send for online play is also kept on our server, as described above. "
                   "The copy on your device is removed when you delete the app or clear your browser data.")
    else:
        intro_ja = (f'<p>{esc(cfg["name"]["ja"])}（以下「このアプリ」）は、遊ぶ人の個人情報を集めません。'
                    f'アカウントの登録、広告、アクセス解析、トラッキングはありません。{net_ja}</p>\n')
        intro_en = (f'<p>{esc(cfg["name"]["en"])} ("the app") does not collect any personal information. '
                    f'There are no accounts, ads, analytics or tracking. {net_en}</p>\n')
        kids_ja = "<h3>子どもの利用</h3>\n<p>年齢にかかわらず、このアプリが個人情報を集めることはありません。</p>\n"
        kids_en = "<h3>Children</h3>\n<p>The app does not collect personal information from anyone, including children.</p>\n"
        contact_ja = contact_en = ""
        if ads:   # 広告のあるアプリ：「広告はない」「何も集めない」と書かない
            intro_ja = (f'<p>{esc(cfg["name"]["ja"])}（以下「このアプリ」）は、名前やメールアドレスなどの登録を求めません。'
                        'アカウントの登録と、運営によるアクセス解析はありません。ネットへの通信は、下の'
                        f'{"Game Center と広告" if gc_parts else "広告"}だけです。</p>\n')
            intro_en = (f'<p>{esc(cfg["name"]["en"])} ("the app") does not ask for your name, email address or an account, '
                        'and we do not run our own analytics. Its only connections to the internet are '
                        f'{"Game Center and ads" if gc_parts else "ads"}, described below.</p>\n')
            kids_ja = "<h3>子どもの利用</h3>\n<p>運営が子どもの個人情報を集めることはありません。広告で送られるものは、上の「広告」のとおりです。</p>\n"
            kids_en = ("<h3>Children</h3>\n<p>We do not collect personal information from children ourselves. "
                       "What is sent for ads is described in \"Ads\" above.</p>\n")
        keep_ja = "を、この端末の中だけに保存します。外へは送りません。アプリを削除すると消えます。"
        keep_en = " on this device only. This data is never sent anywhere and is removed when you delete the app."
    ads_ja = ads_en = ""
    if ads:
        ads_ja, ads_en = ADS_JA, ADS_EN
        check = intro_ja + intro_en
        if online:   # ゲームが online.json に「広告」の節を書いていれば、それを使う（同じ話を2回のせない）
            op = online["privacy"]
            if any("広告" in str(sec.get("h", "")) for sec in op["ja"]["sections"]):
                ads_ja = ads_en = ""
            check = op["ja"]["intro"] + op["en"]["intro"]   # 「広告はない」の点検は、はじめの文だけ（「ブラウザ版に広告はありません」は正しい）
        found = [w for w in NO_ADS_WORDS if w in check]
        if found:   # オンライン対戦の文は、ゲームの docs/kobo/online.json で直す
            print(f"::warning::docs/{app}/privacy.html：広告のあるアプリなのに、online.json に「{'」「'.join(found)}」とあります。"
                  "本物の広告を出す前に、ゲームのリポジトリの docs/kobo/online.json を直す")
    ja = f"""<section id="ja" lang="ja"><h2>プライバシーポリシー</h2>
{intro_ja}<h3>端末に保存するもの</h3>
<p>{esc(stored.get("ja", "ゲームの設定と記録"))}{esc(keep_ja)}</p>
{gc_ja}{ads_ja}<h3>お問い合わせ</h3>
<p>サポートのページのお問い合わせフォームは Google フォームを使っています。受け取るのは、書いてもらった名前・メールアドレス・内容だけで、どれも書いた分だけです。返事と不具合の直しのためだけに使います。Google フォームでの扱いは Google のプライバシーポリシーに従います。{esc(contact_ja)}</p>
{kids_ja}<h3>変更</h3>
<p>このポリシーを変えるときは、このページでお知らせします。</p>
<p>運営：{esc(MAKER["ja"])}<br>制定：{esc(date)}</p></section>"""
    en = f"""<section id="en" lang="en"><h2>Privacy Policy</h2>
{intro_en}<h3>Data stored on your device</h3>
<p>The app saves {esc(stored.get("en", "game settings and records"))}{esc(keep_en)}</p>
{gc_en}{ads_en}<h3>Contact</h3>
<p>The contact form on the support page uses Google Forms. We receive only what you choose to enter (name, email address and message) and use it only to reply and fix problems. Google's privacy policy applies to Google Forms.{esc(contact_en)}</p>
{kids_en}<h3>Changes</h3>
<p>If this policy changes, we will update this page.</p>
<p>Operator: {esc(MAKER["en"])}<br>Effective: {esc(date)}</p></section>"""
    foot = '<footer><a href="./">サポート / Support</a>' + ('　<a href="terms.html">利用規約 / Terms of Use</a>' if online else "") + "</footer>"
    body = header(cfg, "プライバシーポリシー / Privacy Policy") + ja + en + foot
    if online:
        desc = f'{cfg["name"]["ja"]}のプライバシーポリシー（オンライン対戦で送るものと、その扱い）。'
    else:
        desc = f'{cfg["name"]["ja"]}（iPhone・iPad）のプライバシーポリシー。' + ("広告で送られるものと、その扱い。" if ads else "個人情報は集めません。")
    return page("", body, f'{cfg["name"]["ja"]} プライバシーポリシー', desc, icon=bool(cfg.get("_icon", True)))


def main():
    shutil.rmtree(DOCS, ignore_errors=True)
    DOCS.mkdir()
    (DOCS / ".nojekyll").write_text("")
    items = []
    for d in sorted(p for p in (ROOT / "apps").iterdir() if (p / "pages.json").exists()):
        pg = json.loads((d / "pages.json").read_text(encoding="utf-8"))
        is_app = (d / "app.json").exists()
        if is_app:
            cfg = json.loads((d / "app.json").read_text(encoding="utf-8"))
        else:   # App Store に出す前のゲーム（ページだけ）
            cfg = {**pg["web"], "_web": True}
        icon = d / cfg.get("icon", "icon.png")
        cfg["_icon"] = icon.exists()
        if is_app and not cfg["_icon"]:
            raise SystemExit(f"{icon} がありません")
        online = online_text(cfg)
        if pg.get("online") and online is None:
            print(f"::notice::docs/{d.name}/ は作りません（game.ref の docs/kobo/online.json がまだない）")
            continue
        out = DOCS / d.name
        out.mkdir()
        if cfg["_icon"]:
            Image.open(icon).convert("RGB").resize((128, 128), Image.LANCZOS).save(out / "icon.png", optimize=True)
        (out / "index.html").write_text(support(d.name, cfg, pg, online), encoding="utf-8")
        (out / "privacy.html").write_text(privacy(d.name, cfg, pg, game_center_parts(cfg), online), encoding="utf-8")
        if online:
            (out / "terms.html").write_text(terms(d.name, cfg, pg, online), encoding="utf-8")
        if is_app:
            items.append(f'<li><a href="{d.name}/">{esc(cfg["name"]["ja"])} / {esc(cfg["name"]["en"])}</a></li>')
        print(f"docs/{d.name}/" + ("（利用規約も）" if online else ""))
    body = ('<header><div><h1>あそびトーク ゲーム工房のアプリ</h1><p>Apps from the asobi-talk Game Workshop</p></div></header>'
            f'<section><ul>{"".join(items)}</ul></section>')
    (DOCS / "index.html").write_text(page("", body, "ゲーム工房のアプリ", "あそびトーク ゲーム工房の iPhone・iPad アプリ。"), encoding="utf-8")


if __name__ == "__main__":
    main()
