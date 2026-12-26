// ごほうび動画（リワード広告・AdMob）。app.json の "ads" があるアプリだけ（scripts/prepare.py が広告の部品を足す）。
// 部品のないアプリでは canImport が false になり、このファイルは空になる。
//   ・広告はごほうび動画だけ。バナーや勝手に出る広告は作らない
//   ・追跡の許可（ATT）は出さない（AppTrackingTransparency を呼ばない・広告 ID は使わない）
//   ・起動 → 同意の確かめ（UMP）→ 広告の部品を始める → 1本先に読みこむ。ページの読みこみは待たせない
//   ・ページの JS（下の script）が window.APP_AD_〜 を用意し、こちらからは window.__APP_AD で知らせる

#if canImport(GoogleMobileAds)
import GoogleMobileAds
import UIKit
import UserMessagingPlatform

@MainActor
final class GameAds: NSObject, FullScreenContentDelegate {
    static let shared = GameAds()

    /// Info.plist の GameAds と GameAdRewarded（リワードの枠の番号）
    nonisolated static var unitID: String? {
        guard (Bundle.main.object(forInfoDictionaryKey: "GameAds") as? Bool) == true,
              let id = Bundle.main.object(forInfoDictionaryKey: "GameAdRewarded") as? String, !id.isEmpty else { return nil }
        return id
    }

    /// ページの最初に入れる JS（GameBridge.startScript の関数の中に入る。h＝messageHandlers.app・post＝送る関数）。
    /// scripts/test_ads.py が、この文字をそのまま Chromium で動かして点検する
    nonisolated static let script = #"""
    window.APP_AD_READY=false;window.APP_AD_PRIVACY=false;
    var adWait=null,adSeq=0;
    window.APP_AD_REWARD=function(){
      if(adWait||window.APP_AD_READY!==true)return Promise.resolve('unavailable');
      return new Promise(function(done){
        var id=++adSeq;adWait={id:id,done:done};
        try{h.postMessage({type:'adReward',id:id})}catch(e){adWait=null;done('unavailable')}
      });
    };
    window.APP_AD_PRIVACY_OPEN=function(){post({type:'adPrivacy'})};
    window.__APP_AD=function(kind,a,b){
      if(kind==='state'){
        a=a===true;b=b===true;
        if(window.APP_AD_READY===a&&window.APP_AD_PRIVACY===b)return;
        window.APP_AD_READY=a;window.APP_AD_PRIVACY=b;window.dispatchEvent(new Event('app-ad'));
      }else if(kind==='open'||kind==='close'){
        window.dispatchEvent(new Event('app-ad-'+kind));
      }else if(kind==='result'&&adWait&&adWait.id===a){
        var w=adWait;adWait=null;w.done(b==='rewarded'||b==='closed'?b:'unavailable');
      }
    };
    """#

    private static let maxAge: TimeInterval = 50 * 60       // 広告は1時間で切れるので、その前に取りかえる
    private static let giveUpAfter: TimeInterval = 3 * 60   // 閉じた知らせが来ないときに答えるまで
    private static let retryDelays: [TimeInterval] = [30, 60, 120, 240, 480, 600]

    private weak var bridge: GameBridge?
    private var asking = false        // 同意を確かめているとちゅう
    private var started = false       // 広告の部品を始めた
    private var loading = false
    private var failures = 0
    private var timer: Task<Void, Never>?   // 読みこみなおし（失敗のあと・古くなる前）

    private var stock: RewardedAd?     // 読みこんで待っている1本
    private var loadedAt = Date.distantPast

    // 見せているあいだ
    private var showing: RewardedAd?
    private var call: Int?            // まだ答えていない APP_AD_REWARD の番号
    private var earned = false
    private var opened = false
    private var giveUp: Task<Void, Never>?

    private var fresh: Bool {
        let age = Date().timeIntervalSince(loadedAt)
        return stock != nil && age >= 0 && age < Self.maxAge
    }

    // MARK: - 起動と同意

    /// アプリの起動のとき（GameApp.init）
    func start() {
        guard Self.unitID != nil else { return }
        NotificationCenter.default.addObserver(self, selector: #selector(cameBack),
                                               name: UIApplication.willEnterForegroundNotification, object: nil)
        askConsent()
    }

    @objc private func cameBack() {
        refresh()
    }

    /// 足りないものを進める：始めていなければ同意から、始めていれば読みこみ
    private func refresh() {
        if started { load() } else { askConsent() }
        sendState()
    }

    /// 同意の確かめ（UMP）。同意の画面が要らない地域では何も出ない。失敗しても、前の回の答え（canRequestAds）で進める
    private func askConsent() {
        guard !started, !asking else { return }
        asking = true
        timer?.cancel()
        ConsentInformation.shared.requestConsentInfoUpdate(with: RequestParameters()) { [weak self] error in
            let updated = error == nil
            Task { @MainActor [weak self] in
                guard let self else { return }
                var ok = updated
                if updated {
                    do { try await ConsentForm.loadAndPresentIfRequired(from: self.topController()) } catch { ok = false }
                }
                self.asking = false
                self.startAds()
                if !self.started && !ok { self.retryLater() }
                self.sendState()
            }
        }
    }

    private func startAds() {
        guard !started, ConsentInformation.shared.canRequestAds else { return }
        started = true
        failures = 0
        MobileAds.shared.start()
        load()
    }

    private func openPrivacy() {
        guard ConsentInformation.shared.privacyOptionsRequirementStatus == .required, showing == nil else { return }
        Task { @MainActor in
            try? await ConsentForm.presentPrivacyOptionsForm(from: topController())
            // 同意が変わったかもしれないので、前の同意で読みこんだ広告は使わない
            stock = nil
            startAds()
            refresh()
        }
    }

    // MARK: - 読みこみ

    private func load() {
        guard started, !loading, showing == nil, !fresh, let unit = Self.unitID else { return }
        stock = nil
        guard ConsentInformation.shared.canRequestAds else { return }
        timer?.cancel()
        loading = true
        Task { @MainActor in
            do {
                let got = try await RewardedAd.load(with: unit, request: Request())
                got.fullScreenContentDelegate = self
                stock = got
                loadedAt = Date()
                failures = 0
                after(Self.maxAge + 1)
            } catch {
                retryLater()
            }
            loading = false
            sendState()
        }
    }

    /// 30秒 → 1分 → … 最長10分で間をあけて、もう一度
    private func retryLater() {
        after(Self.retryDelays[min(failures, Self.retryDelays.count - 1)])
        failures += 1
    }

    private func after(_ seconds: TimeInterval) {
        timer?.cancel()
        timer = Task { @MainActor [weak self] in
            try? await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000))
            guard !Task.isCancelled else { return }
            self?.refresh()
        }
    }

    // MARK: - ページとのやりとり（GameBridge から）

    /// ページを読み終えたとき（開きなおしたときも）。いまの状態を伝える
    func pageDidLoad(_ bridge: GameBridge) {
        self.bridge = bridge
        sendState()
    }

    func handle(_ type: String, id: Int?, from bridge: GameBridge) {
        self.bridge = bridge
        switch type {
        case "adReward": if let id { show(id) }
        case "adPrivacy": openPrivacy()
        default: break
        }
    }

    private func send(_ args: String) {
        bridge?.webView?.evaluateJavaScript("window.__APP_AD&&window.__APP_AD(\(args))")
    }

    private func sendState() {
        guard Self.unitID != nil else { return }
        let info = ConsentInformation.shared
        let ready = fresh && showing == nil && info.canRequestAds
        send("'state',\(ready),\(info.privacyOptionsRequirementStatus == .required)")
    }

    private func answer(_ result: String) {
        guard let id = call else { return }
        call = nil
        send("'result',\(id),'\(result)'")
    }

    // MARK: - 見せる

    /// いちばん上に出ている画面（共有メニューと同じ取り方＝GameBridge.topController）
    private func topController() -> UIViewController? {
        var top = bridge?.webView?.window?.rootViewController
        while let next = top?.presentedViewController { top = next }
        return top
    }

    private func show(_ id: Int) {
        guard showing == nil, fresh, ConsentInformation.shared.canRequestAds, let ad = stock,
              let top = topController(), !(top is UIActivityViewController) else {
            // 出せない（古くなった・ほかの画面が出ている など）。すぐ答えて、要れば読みこみなおす
            send("'result',\(id),'unavailable'")
            refresh()
            return
        }
        showing = ad
        stock = nil
        call = id
        earned = false
        opened = false
        timer?.cancel()
        sendState()
        ad.present(from: top) { [weak self] in
            self?.earned = true
        }
        giveUp = Task { @MainActor [weak self, weak top] in
            try? await Task.sleep(nanoseconds: UInt64(Self.giveUpAfter * 1_000_000_000))
            guard !Task.isCancelled, let self, self.showing != nil else { return }
            // 閉じた知らせが来ない。Promise を残さないように答える。広告の画面がもうなければ、あと片づけもする
            if top?.presentedViewController == nil {
                self.finish("closed")
            } else {
                self.answer(self.earned ? "rewarded" : "closed")
            }
        }
    }

    /// 広告が終わった：画面が閉じた知らせ → 答え → 次の1本
    private func finish(_ result: String) {
        giveUp?.cancel()
        giveUp = nil
        if opened { send("'close'") }
        answer(earned ? "rewarded" : result)
        showing = nil
        opened = false
        refresh()
    }

    private func isShowing(_ ad: FullScreenPresentingAd) -> Bool {
        guard let showing else { return false }
        return (ad as AnyObject) === showing
    }

    func adWillPresentFullScreenContent(_ ad: FullScreenPresentingAd) {
        guard isShowing(ad), !opened else { return }
        opened = true
        send("'open'")
    }

    func adDidDismissFullScreenContent(_ ad: FullScreenPresentingAd) {
        guard isShowing(ad) else { return }
        finish("closed")
    }

    func ad(_ ad: FullScreenPresentingAd, didFailToPresentFullScreenContentWithError error: Error) {
        guard isShowing(ad) else { return }
        finish("unavailable")
    }
}
#endif
