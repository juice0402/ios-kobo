import SwiftUI
import WebKit

struct GameWebView: UIViewRepresentable {
    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIView(context: Context) -> GameHostView {
        GameHostView(coordinator: context.coordinator)
    }

    func updateUIView(_ uiView: GameHostView, context: Context) {}

    final class Coordinator: NSObject, WKNavigationDelegate, WKUIDelegate {
        weak var bridge: GameBridge?
        // 起動の守り（app.json の "launchGuard"）のアプリだけ入る。ないアプリは nil＝前と同じ動き
        var onFinish: (() -> Void)?
        var onTerminate: ((WKWebView) -> Void)?

        // 読み終えたら、ゲームから呼べる関数の側に知らせる（Game Center のログインなど）
        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            bridge?.pageDidLoad()
            onFinish?()
            webView.scrollView.pinchGestureRecognizer?.isEnabled = false   // 読みこみのあとに WebKit が戻すことがある
        }

        // ゲームの中のリンク（クレジットのライセンスなど）は Safari で開き、アプリの画面は替えない
        func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                     decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            if let url = action.request.url, let scheme = url.scheme?.lowercased(),
               ["http", "https", "mailto", "tel"].contains(scheme),
               action.targetFrame?.isMainFrame ?? true {
                UIApplication.shared.open(url)
                decisionHandler(.cancel)
                return
            }
            decisionHandler(.allow)
        }

        // target="_blank" や window.open
        func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                     for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
            if let url = action.request.url, let scheme = url.scheme?.lowercased(),
               scheme != "file", scheme != GameSchemeHandler.scheme {
                UIApplication.shared.open(url)
            }
            return nil
        }

        // メモリ不足などでページの処理が落ちたら、開きなおす（記録は端末に残っている）
        func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
            if let onTerminate { onTerminate(webView) } else { webView.reload() }
        }

        // alert / confirm をアプリのダイアログで出す
        func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                     initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
            let alert = UIAlertController(title: nil, message: message, preferredStyle: .alert)
            alert.addAction(UIAlertAction(title: "OK", style: .default) { _ in completionHandler() })
            present(alert, from: webView, orElse: completionHandler)
        }

        func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                     initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
            let alert = UIAlertController(title: nil, message: message, preferredStyle: .alert)
            alert.addAction(UIAlertAction(title: "Cancel", style: .cancel) { _ in completionHandler(false) })
            alert.addAction(UIAlertAction(title: "OK", style: .default) { _ in completionHandler(true) })
            present(alert, from: webView) { completionHandler(false) }
        }

        private func present(_ alert: UIAlertController, from view: UIView, orElse fallback: @escaping () -> Void) {
            var top = view.window?.rootViewController
            while let next = top?.presentedViewController { top = next }
            guard let top else { fallback(); return }
            top.present(alert, animated: true)
        }
    }
}

/// WKWebView を入れる箱。画面の大きさが決まってからゲームを読み込み、大きい画面では拡大する
final class GameHostView: UIView {
    let webView: WKWebView
    private let bridge = GameBridge()
    private var loaded = false
    private var zoom: CGFloat = 1
    // 起動の守り（"launchGuard" のアプリだけ使う・12/17 むかいの席）
    private let guarded = GameSettings.launchGuard
    private var pageReady = false          // ページを読み終えたか（didFinish）
    private var syncRound = 0              // cameBack の予約の番号（古い予約は動かさない）
    private var reloadTimes: [Date] = []   // ページの処理が落ちて開きなおした時刻
    private var reloadWaiting = false      // 裏にいるあいだに落ちた → 前にもどってから開きなおす

    init(coordinator: GameWebView.Coordinator) {
        let config = WKWebViewConfiguration()
        config.allowsInlineMediaPlayback = true
        config.mediaTypesRequiringUserActionForPlayback = []
        config.dataDetectorTypes = []
        config.suppressesIncrementalRendering = true
        // iPad でもスマホと同じ組み方にする（パソコン向けの表示だと、画面の幅がずれてタップの位置もずれる）
        config.defaultWebpagePreferences.preferredContentMode = .mobile
        // origin "scheme" のアプリ：Game/ のファイルを kobo://localhost/ で返す（WKWebView を作る前に登録する）
        if GameSettings.servesFromScheme, let res = Bundle.main.resourceURL {
            config.setURLSchemeHandler(GameSchemeHandler(root: res.appendingPathComponent("Game")),
                                       forURLScheme: GameSchemeHandler.scheme)
        }
        webView = WKWebView(frame: .zero, configuration: config)
        super.init(frame: .zero)

        backgroundColor = .clear
        webView.navigationDelegate = coordinator
        webView.uiDelegate = coordinator
        bridge.webView = webView
        coordinator.bridge = bridge
        webView.isOpaque = false
        webView.backgroundColor = .clear
        webView.scrollView.backgroundColor = .clear
        webView.scrollView.isScrollEnabled = false
        webView.scrollView.bounces = false
        webView.scrollView.contentInsetAdjustmentBehavior = .never
        webView.allowsLinkPreview = false
        webView.allowsBackForwardNavigationGestures = false
        #if DEBUG
        if #available(iOS 16.4, *) { webView.isInspectable = true }
        #endif
        webView.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        addSubview(webView)
        // ホーム画面からもどったときに、ページの大きさを画面に合わせなおす（12/13 むかいの席・下の cameBack）
        NotificationCenter.default.addObserver(self, selector: #selector(cameBack),
                                               name: UIApplication.didBecomeActiveNotification, object: nil)
        if guarded {
            coordinator.onFinish = { [weak self] in self?.pageReady = true }
            coordinator.onTerminate = { [weak self] _ in self?.pageDied() }
        }
    }

    // 起動の守り：ページの処理が落ちたときの開きなおしを、裏にいるあいだは待ち、60秒に3回までにする
    // （落ちる → 開きなおす → また落ちる、のくり返しでアプリごと止められないように）
    private func pageDied() {
        pageReady = false
        syncRound += 1
        guard UIApplication.shared.applicationState == .active else { reloadWaiting = true; return }
        reloadPage()
    }

    private func reloadPage() {
        reloadWaiting = false
        let now = Date()
        reloadTimes = reloadTimes.filter { now.timeIntervalSince($0) < 60 }
        guard reloadTimes.count < 3 else { return }
        reloadTimes.append(now)
        if webView.url == nil { load(scriptsReady: true) } else { webView.reload() }
    }

    // 裏にいるあいだに iPadOS がアプリの画面を別の大きさで組みなおすことがあり（アプリの切りかえの絵のため）、
    // もどったあともページの中の大きさ（innerWidth・100vw）だけが細いまま残ることがある
    // （12/13 iPad mini の縦で、むかいの席が左はしの約 438pt にだけ出た）。
    // もどったら組みなおし、ページの大きさ（innerWidth・innerHeight）か表示の倍率（visualViewport.scale・
    // scrollView の zoomScale）が画面とずれていれば、倍率を戻し、WKWebView の大きさをいったん 1pt 変えてから戻して
    // WebKit に伝えなおす。ずれていなくても、1回目の点検のあとに resize を1回送る（ゲームが大きさを測りなおす）。
    // 12/15 iPad mini で、もどると UI がとても小さく（縦の割合で縮んだように）見えた → 倍率の点検と点検の回数を足した
    @objc private func cameBack() {
        guard loaded else { return }
        if guarded {
            // 起動の守り：読みこみのとちゅうのページにはさわらない（起動のすぐあとの didBecomeActive もここに来る）。
            // 前の予約は動かさず、1秒後の「見つからなくても 1pt 動かす」もしない（ずれを見つけたときだけ直す）
            if reloadWaiting { reloadPage(); return }
            guard pageReady else { return }
            setNeedsLayout()
            layoutIfNeeded()
            syncRound += 1
            let round = syncRound
            for (i, delay) in [0.3, 1.0, 2.5, 5.0].enumerated() {
                DispatchQueue.main.asyncAfter(deadline: .now() + delay) { [weak self] in
                    guard let self, self.syncRound == round, self.pageReady,
                          UIApplication.shared.applicationState == .active else { return }
                    self.syncPageSize(alwaysResize: i == 0)
                }
            }
            return
        }
        setNeedsLayout()
        layoutIfNeeded()
        // 2回目（1秒後）は、ずれが見つからなくても1回だけ大きさを伝えなおす（見えないずれの保険）
        for (i, delay) in [0.3, 1.0, 2.5, 5.0].enumerated() {
            DispatchQueue.main.asyncAfter(deadline: .now() + delay) { [weak self] in
                self?.syncPageSize(alwaysResize: i == 0, unitsCheckForce: i == 1)
            }
        }
    }

    private func syncPageSize(alwaysResize: Bool, unitsCheckForce: Bool = false) {
        guard window != nil, bounds.width > 0, bounds.height > 0 else { return }
        if webView.frame != bounds { webView.frame = bounds }
        let sv = webView.scrollView
        let zoomOff = abs(sv.zoomScale - sv.minimumZoomScale) > 0.001
        let z = max(webView.pageZoom, 0.1)
        let want = CGSize(width: bounds.width / z, height: bounds.height / z)
        // 100vw・100vh の箱の大きさも測る（12/15 iPad mini：もどったあと innerWidth は正しいのに、vw・vh だけが
        // アプリの切りかえの小さな絵の大きさのまま残り、vw・vh で決めている文字や板がとても小さくなった）
        let js = "(function(){var d=document.createElement('div');"
            + "d.style.cssText='position:fixed;left:0;top:0;width:100vw;height:100vh;visibility:hidden;pointer-events:none';"
            + "document.documentElement.appendChild(d);var r=d.getBoundingClientRect();d.remove();"
            + "return [innerWidth,innerHeight,window.visualViewport?visualViewport.scale:1,r.width,r.height]})()"
        webView.evaluateJavaScript(js) { [weak self] result, _ in
            guard let self else { return }
            var off = zoomOff || unitsCheckForce
            if let s = result as? [NSNumber], s.count == 5 {
                let iw = s[0].doubleValue, ih = s[1].doubleValue
                off = off || abs(iw - want.width) > 2 || abs(ih - want.height) > 2
                off = off || abs(s[3].doubleValue - iw) > 2 || abs(s[4].doubleValue - ih) > 2
                // 倍率はゲームの initial-scale のとおり（いつもの 1）のときだけくらべる
                if abs(sv.minimumZoomScale - 1) < 0.001 { off = off || abs(s[2].doubleValue - 1) > 0.01 }
            }
            guard off else {
                if alwaysResize { self.webView.evaluateJavaScript("window.dispatchEvent(new Event('resize'));") }
                return
            }
            if zoomOff { sv.setZoomScale(sv.minimumZoomScale, animated: false) }
            var nudged = self.bounds
            nudged.size.width -= 1
            nudged.size.height -= 1
            self.webView.frame = nudged
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.05) { [weak self] in
                guard let self else { return }
                self.webView.frame = self.bounds
                self.webView.setNeedsLayout()
                self.webView.layoutIfNeeded()
                if abs(self.webView.scrollView.zoomScale - self.webView.scrollView.minimumZoomScale) > 0.001 {
                    self.webView.scrollView.setZoomScale(self.webView.scrollView.minimumZoomScale, animated: false)
                }
                self.webView.evaluateJavaScript("window.dispatchEvent(new Event('resize'));")
            }
        }
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    // 窓の最小の幅（app.json の "minWindowWidth"・iPad で窓を細くしたとき。12/12 むかいの席だけ）。iPhone では何もしない
    override func didMoveToWindow() {
        super.didMoveToWindow()
        let w = GameSettings.minWindowWidth
        // 起動の守り：iPhone では窓の大きさを決めない（iPhone の画面は 480pt より細いことがある）
        if guarded, UIDevice.current.userInterfaceIdiom != .pad { return }
        guard w > 0, let limits = window?.windowScene?.sizeRestrictions, limits.minimumSize.width < w else { return }
        limits.minimumSize = CGSize(width: w, height: limits.minimumSize.height)
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        webView.frame = bounds
        guard bounds.width > 0, bounds.height > 0 else { return }
        let z = Self.zoom(for: bounds.size)
        if !loaded {
            loaded = true
            zoom = z
            webView.pageZoom = z
            load()
        } else if abs(z - zoom) > 0.01 {
            zoom = z
            webView.pageZoom = z
            webView.evaluateJavaScript("window.APP_ZOOM=\(z);window.dispatchEvent(new Event('resize'));")
        }
        webView.scrollView.pinchGestureRecognizer?.isEnabled = false
    }

    /// iPhone ではそのまま（1倍）。iPad のように広い画面では、ゲームの大きさが画面いっぱいになるまで拡大
    static func zoom(for size: CGSize) -> CGFloat {
        guard let fit = GameSettings.fitSize else { return 1 }
        let z = min(size.width / fit.width, size.height / fit.height)
        guard z > 1.15 else { return 1 }
        return (z * 20).rounded(.down) / 20
    }

    private func load(scriptsReady: Bool = false) {
        let ucc = webView.configuration.userContentController
        if !scriptsReady {
            // 端末の言語をゲームに渡す（WKWebView の navigator.language は英語のままになることがあるため）
            let langs = (try? JSONSerialization.data(withJSONObject: Locale.preferredLanguages))
                .flatMap { String(data: $0, encoding: .utf8) } ?? "[]"
            var start = "window.APP_LANGS=\(langs);window.APP_PLATFORM='ios';window.APP_ZOOM=\(zoom);"
            for name in GameSettings.langGlobals where name.range(of: "^[A-Za-z_$][A-Za-z0-9_$]*$", options: .regularExpression) != nil {
                start += "window.\(name)=window.APP_LANGS;"
            }
            // 消音スイッチに従う（iOS 16.4 から）。"audio": "playback" のアプリは、ページの音も消音スイッチで止めない
            // （Web Audio だけのページは WebKit が ambient にするため、ページの側でも playback と伝える。GameApp.init と組）
            let webAudio = GameSettings.audio == "playback" ? "playback" : "ambient"
            start += "try{if(navigator.audioSession)navigator.audioSession.type='\(webAudio)'}catch(e){}"
            // ゲームから呼べる関数（振動・Game Center・共有。GameBridge.swift）
            ucc.add(bridge, name: "app")
            start += GameBridge.startScript
            ucc.addUserScript(WKUserScript(source: start, injectionTime: .atDocumentStart, forMainFrameOnly: true))

            // ピンチやダブルタップで画面が拡大しないようにする（ゲームの viewport に user-scalable=no がないと、
            // メニューなどで拡大できてしまった・11/25）。ゲームの viewport の width・viewport-fit などはそのまま。
            // iPad の拡大（pageZoom・APP_ZOOM）は別のしくみなので変わらない
            let noZoom = "(function(){function fix(){var m=document.querySelector('meta[name=viewport]');"
                + "if(!m){m=document.createElement('meta');m.name='viewport';m.content='width=device-width';(document.head||document.documentElement).appendChild(m)}"
                + "var kv={},keys=[];(m.content||'').split(',').forEach(function(p){var a=p.split('='),k=(a[0]||'').trim().toLowerCase();"
                + "if(k){if(!(k in kv))keys.push(k);kv[k]=(a[1]||'').trim()}});"
                + "var s=kv['initial-scale']||'1';['initial-scale','minimum-scale','maximum-scale','user-scalable'].forEach(function(k){if(!(k in kv))keys.push(k)});"
                + "kv['initial-scale']=s;kv['minimum-scale']=s;kv['maximum-scale']=s;kv['user-scalable']='no';"
                + "var c=keys.map(function(k){return kv[k]?k+'='+kv[k]:k}).join(',');if(m.content!==c)m.content=c}"
                + "fix();window.addEventListener('load',fix)})();"
            ucc.addUserScript(WKUserScript(source: noZoom, injectionTime: .atDocumentEnd, forMainFrameOnly: true))

            // 長押しのメニュー・文字の選択・タップの灰色を出さない（アプリらしい手ざわり）。manipulation＝ダブルタップで拡大しない
            let css = "html{-webkit-touch-callout:none;-webkit-user-select:none;user-select:none;-webkit-tap-highlight-color:transparent;touch-action:manipulation}"
                + "input,textarea,[contenteditable]{-webkit-user-select:text;user-select:text}"
            let addCSS = "(function(){var s=document.createElement('style');s.textContent=\(Self.jsString(css));document.head.appendChild(s)})();"
            ucc.addUserScript(WKUserScript(source: addCSS, injectionTime: .atDocumentEnd, forMainFrameOnly: true))

            // スクショの自動撮影のときだけ（scripts/screens.sh が環境変数で渡す）
            if let shot = ProcessInfo.processInfo.environment["SHOT_JS"], !shot.isEmpty {
                let run = "window.addEventListener('load',function(){setTimeout(function(){try{\(shot)}catch(e){console.log(e)}},400)});"
                ucc.addUserScript(WKUserScript(source: run, injectionTime: .atDocumentEnd, forMainFrameOnly: true))
            }
        }

        guard let base = Bundle.main.resourceURL,
              case let url = base.appendingPathComponent(GameSettings.entry),
              FileManager.default.fileExists(atPath: url.path) else {
            webView.loadHTMLString("<p style='font:20px sans-serif;padding:40px'>Game file not found.</p>", baseURL: nil)
            return
        }
        if GameSettings.servesFromScheme {
            // GameEntry は "Game/index.html"。kobo://localhost/ は Game/ を指すので、先頭の Game/ をとる
            let rel = GameSettings.entry.hasPrefix("Game/") ? String(GameSettings.entry.dropFirst(5)) : GameSettings.entry
            if let schemeURL = GameSchemeHandler.url(for: rel) {
                webView.load(URLRequest(url: schemeURL))
                return
            }
        }
        webView.loadFileURL(url, allowingReadAccessTo: url.deletingLastPathComponent())
    }

    private static func jsString(_ s: String) -> String {
        let data = (try? JSONSerialization.data(withJSONObject: [s])) ?? Data("[\"\"]".utf8)
        let arr = String(data: data, encoding: .utf8) ?? "[\"\"]"
        return "\(arr)[0]"
    }
}
