#!/usr/bin/env python3
"""ごほうび動画の広告（app.json の ads）のテスト。本物の広告も AdMob も使わない

  python3 scripts/test_ads.py

  - prepare.py：ads の形の点検・審査に出す mode の止め・ads のあるアプリだけ部品と Info.plist が変わる
  - pages.py：ads のあるアプリだけプライバシーポリシーに広告の節
  - GameAds.swift の JS（ページとの橋）を Chromium で動かす（messageHandlers はにせもの）
"""
import contextlib
import copy
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pages  # noqa: E402
import prepare  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SUMO = json.loads((ROOT / "apps" / "sumo" / "app.json").read_text(encoding="utf-8"))
SUMO.pop("ads", None)
REAL = {"appId": "ca-app-pub-1111222233334444~1234567890", "rewarded": "ca-app-pub-1111222233334444/0987654321"}


def quiet(fn, *a):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        r = fn(*a)
    return r, out.getvalue()


class Config(unittest.TestCase):
    def ok(self, ads, mode=""):
        return quiet(prepare.ads_config, {"ads": ads}, mode)[0]

    def ng(self, ads, word, mode=""):
        out = io.StringIO()
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(out):
            prepare.ads_config({"ads": ads}, mode)
        self.assertIn(word, out.getvalue())

    def test_ok(self):
        self.assertIsNone(prepare.ads_config({}, "review"))
        self.assertEqual(self.ok({"test": True}), {**prepare.ADS_TEST, "test": True})
        for mode in ("check", "testflight", "preview"):
            self.assertTrue(self.ok({"test": True}, mode)["test"])
        for mode in ("check", "testflight", "store", "review"):
            self.assertEqual(self.ok(REAL, mode), {**REAL, "test": False})
        # 本物のアプリ ID＋テスト用の枠（同意の確かめを本物の設定でためす形）
        mixed = {"appId": REAL["appId"], "test": True}
        for mode in ("", "check", "testflight"):
            self.assertEqual(self.ok(mixed, mode),
                             {"appId": REAL["appId"], "rewarded": prepare.ADS_TEST["rewarded"], "test": True})

    def test_bad_shape(self):
        for bad in (None, True, [], {}, "test"):
            self.ng(bad, "app.json の ads は")
        self.ng({"test": True, "banner": "x"}, "知らない項目: banner")
        self.ng({"test": False}, "true だけ")
        self.ng({"test": 1}, "true だけ")
        self.ng({"test": True, **REAL}, "いっしょ")
        self.ng({"test": True, "rewarded": REAL["rewarded"]}, "いっしょ")
        self.ng({"test": True, "appId": prepare.ADS_TEST["appId"]}, "テスト用の番号")
        self.ng({"test": True, "appId": REAL["rewarded"]}, "ads.appId")
        self.ng({"appId": REAL["appId"]}, "ads.rewarded")
        self.ng({"rewarded": REAL["rewarded"]}, "ads.appId")
        self.ng({"appId": REAL["rewarded"], "rewarded": REAL["rewarded"]}, "ads.appId")
        self.ng({**REAL, "rewarded": REAL["rewarded"] + "1"}, "ads.rewarded")
        self.ng({**REAL, "rewarded": REAL["rewarded"] + "\n"}, "ads.rewarded")
        self.ng(dict(prepare.ADS_TEST), "テスト用の番号")
        self.ng({**REAL, "rewarded": "ca-app-pub-9999222233334444/0987654321"}, "ちがうアカウント")

    def test_stop_review(self):
        for mode in ("store", "review"):
            self.ng({"test": True}, "テスト用の広告のまま審査に出せない", mode)
            self.ng({"appId": REAL["appId"], "test": True}, "テスト用の広告のまま審査に出せない", mode)

    def test_workflow_passes_mode(self):
        yml = (ROOT / ".github" / "workflows" / "ios.yml").read_text(encoding="utf-8")
        calls = [x for x in yml.splitlines() if "scripts/prepare.py" in x]
        self.assertEqual(len(calls), 2)
        for x in calls:
            self.assertIn('--mode "$MODE"', x)


class Project(unittest.TestCase):
    def make(self, ads):
        with tempfile.TemporaryDirectory() as d:
            proj = Path(d) / "project"
            quiet(prepare.make_project, "sumo", copy.deepcopy(SUMO), proj, "1", None, ads)
            return json.loads((proj / "project.json").read_text(encoding="utf-8"))

    def test_without_ads(self):
        text = json.dumps(self.make(None))
        for word in ("packages", "dependencies", "GAD", "GameAd", "SKAdNetwork", "OTHER_LDFLAGS"):
            self.assertNotIn(word, text)

    def test_with_ads(self):
        base, spec = self.make(None), self.make({**prepare.ADS_TEST, "test": True})
        self.assertNotIn("UserTracking", json.dumps(spec))   # 追跡の許可は出さない
        self.assertEqual(spec.pop("packages"), prepare.ADS_PACKAGES)
        target = spec["targets"]["App"]
        self.assertEqual(target.pop("dependencies"), [{"package": n} for n in prepare.ADS_PACKAGES])
        self.assertEqual(target["settings"]["base"].pop("OTHER_LDFLAGS"), ["$(inherited)", "-ObjC"])
        info = target["info"]["properties"]
        self.assertIs(info.pop("GameAds"), True)
        self.assertEqual(info.pop("GADApplicationIdentifier"), prepare.ADS_TEST["appId"])
        self.assertEqual(info.pop("GameAdRewarded"), prepare.ADS_TEST["rewarded"])
        ids = [x["SKAdNetworkIdentifier"] for x in info.pop("SKAdNetworkItems")]
        self.assertEqual(ids[0], "cstr6suwn9.skadnetwork")   # Google
        self.assertEqual(len(ids), len(set(ids)))
        for x in ids:
            self.assertRegex(x, r"^[a-z0-9]{10}\.skadnetwork$")
        self.assertEqual(spec, base)   # ほかは変わらない
        for p in prepare.ADS_PACKAGES.values():
            self.assertRegex(p["exactVersion"], r"^\d+\.\d+\.\d+$")


class Pages(unittest.TestCase):
    CFG = {"name": {"ja": "あ", "en": "A"}}
    PG = {"privacyDate": "2026-12-25"}
    ONLINE = {"date": "2026-12-25", "privacy": {
        "ja": {"intro": "広告とトラッキングはありません。", "sections": [{"h": "あ", "p": ["い"]}]},
        "en": {"intro": "There are no ads.", "sections": [{"h": "a", "p": ["b"]}]}}}

    def html(self, ads, online=None, gc=frozenset()):
        cfg = {**self.CFG, **({"ads": {"test": True}} if ads else {})}
        return quiet(pages.privacy, "x", cfg, self.PG, set(gc), online)

    def test_ads_section(self):
        for online in (None, self.ONLINE):
            page, _ = self.html(True, online)
            self.assertEqual(page.count("<h3>広告</h3>"), 1)
            self.assertEqual(page.count("<h3>Ads</h3>"), 1)
            self.assertIn("Google AdMob", page)
            self.assertIn(pages.ADS_URL, page)
        page, _ = self.html(True, gc={"leaderboard"})
        for word in ("個人情報を集めません", "個人情報は集めません", "広告、アクセス解析、", "no accounts, ads", "does not collect any"):
            self.assertNotIn(word, page)

    def test_no_ads(self):
        for online in (None, self.ONLINE):
            page, out = self.html(False, online)
            self.assertNotIn("AdMob", page)
            self.assertEqual(out, "")

    def test_warns_online_text(self):
        self.assertIn("online.json", self.html(True, self.ONLINE)[1])


def bridge_js():
    """GameBridge.startScript のはじめの部分と GameAds.script を、Swift のファイルから組み立てる"""
    src = (ROOT / "shell" / "Sources" / "GameBridge.swift").read_text(encoding="utf-8")
    head = re.search(r'var js = ((?:\s*\+?\s*"(?:[^"\\]|\\.)*"\n)+)', src).group(1)
    head = "".join(re.findall(r'"((?:[^"\\]|\\.)*)"\n', head))
    ads = (ROOT / "shell" / "Sources" / "GameAds.swift").read_text(encoding="utf-8")
    body = re.search(r'static let script = #"""\n(.*?)\n    """#', ads, re.S).group(1)
    return head + body + "})();"


class Bridge(unittest.TestCase):
    NAMES = ["APP_AD_READY", "APP_AD_REWARD", "APP_AD_PRIVACY", "APP_AD_PRIVACY_OPEN"]
    # にせものの受け手。window.sent に届いたものをためる。イベントは window.ev に
    FAKE = ("window.sent=[];window.ev=[];"
            "window.webkit={messageHandlers:{app:{postMessage:function(m){if(window.broken)throw new Error('x');sent.push(m)}}}};"
            "['app-ad','app-ad-open','app-ad-close'].forEach(function(n){window.addEventListener(n,function(){ev.push(n)})});")

    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception:  # noqa: BLE001  作業場には Playwright の Chromium がなく、ふつうの Chrome だけのことがある
            cls.browser = cls.pw.chromium.launch(channel="chrome")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def page(self, fake=True):
        p = self.browser.new_page()
        self.addCleanup(p.close)
        p.evaluate("s=>{(0,eval)(s)}", (self.FAKE if fake else "") + bridge_js())
        return p

    def test_outside_app(self):
        p = self.page(fake=False)
        self.assertEqual(p.evaluate("n=>n.filter(x=>x in window)", self.NAMES + ["__APP_AD"]), [])

    def test_unavailable(self):
        p = self.page()
        self.assertIs(p.evaluate("APP_AD_READY"), False)
        self.assertEqual(p.evaluate("APP_AD_REWARD()"), "unavailable")   # 用意がない：聞かずにすぐ
        self.assertEqual(p.evaluate("sent.length"), 0)
        p.evaluate("__APP_AD('state',true,false)")
        self.assertEqual(p.evaluate("(()=>{const r=APP_AD_REWARD();__APP_AD('result',sent[0].id,'unavailable');return r})()"), "unavailable")
        p.evaluate("window.broken=true")
        self.assertEqual(p.evaluate("APP_AD_REWARD()"), "unavailable")   # 送れない
        p.evaluate("window.broken=false")
        self.assertEqual(p.evaluate("(()=>{const r=APP_AD_REWARD();__APP_AD('result',sent[1].id,'closed');return r})()"), "closed")

    def test_state_event(self):
        p = self.page()
        p.evaluate("__APP_AD('state',false,false)")
        self.assertEqual(p.evaluate("ev"), [])
        p.evaluate("__APP_AD('state',true,false);__APP_AD('state',true,false)")
        self.assertEqual(p.evaluate("[ev,APP_AD_READY,APP_AD_PRIVACY]"), [["app-ad"], True, False])
        p.evaluate("__APP_AD('state',true,true)")
        self.assertEqual(p.evaluate("[ev.length,APP_AD_PRIVACY]"), [2, True])
        p.evaluate("APP_AD_PRIVACY_OPEN()")
        self.assertEqual(p.evaluate("sent"), [{"type": "adPrivacy"}])

    def test_rewarded_and_closed(self):
        p = self.page()
        for want in ("rewarded", "closed"):
            p.evaluate("ev.length=0;sent.length=0;__APP_AD('state',true,false);ev.length=0")
            got = p.evaluate("""async want=>{const r=APP_AD_REWARD(),id=sent[0].id;let done=false;r.then(()=>{done=true});
                __APP_AD('state',false,false);__APP_AD('open');await new Promise(f=>setTimeout(f,20));const early=done;
                __APP_AD('close');__APP_AD('result',id,want);return [await r,early,ev,sent.length]}""", want)
            self.assertEqual(got, [want, False, ["app-ad", "app-ad-open", "app-ad-close"], 1])

    def test_one_at_a_time(self):
        p = self.page()
        got = p.evaluate("""async()=>{__APP_AD('state',true,false);const a=APP_AD_REWARD(),b=await APP_AD_REWARD(),id=sent[0].id;
            __APP_AD('result',id+5,'rewarded');__APP_AD('result',id,'rewarded');__APP_AD('result',id,'closed');
            return [await a,b,sent.length]}""")
        self.assertEqual(got, ["rewarded", "unavailable", 1])


class Swift(unittest.TestCase):
    def test_guarded(self):
        """広告の部品のないアプリでは、広告のコードが1つも入らない"""
        src = ROOT / "shell" / "Sources"
        guard = re.compile(r"^ *#if canImport\(GoogleMobileAds\)\n.*?^ *#endif\n", re.S | re.M)
        for f in src.glob("*.swift"):
            code = guard.sub("", f.read_text(encoding="utf-8"))
            code = re.sub(r"//.*", "", code)
            self.assertNotRegex(code, r"GameAds|GoogleMobileAds|UserMessagingPlatform|adReward", f.name)
            self.assertNotRegex(code, r"ATTrackingManager|import AppTrackingTransparency", f.name)
        ads = re.sub(r"//.*", "", (src / "GameAds.swift").read_text(encoding="utf-8"))
        self.assertNotRegex(ads, r"ATTrackingManager|import AppTrackingTransparency|ASIdentifierManager")


if __name__ == "__main__":
    unittest.main()
