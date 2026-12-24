// ゲーム工房のアプリの入れ物（全部のゲームで共通）。
// ゲームの HTML はアプリの中の Game/ に入っていて、ネットなしで動く。
// アプリごとの違いは Info.plist の Game〜 の値（scripts/prepare.py が app.json から入れる）。

import SwiftUI
import AVFoundation

@main
struct GameApp: App {
    init() {
        // ふつう：消音スイッチに従い、ほかのアプリの音楽を止めない（ゲームの音のふつうの扱い）
        // app.json の "audio": "playback"（むかいの席）：消音スイッチでも鳴らす。"backgroundAudio" と組で、裏でも鳴らせる
        let category: AVAudioSession.Category = GameSettings.audio == "playback" ? .playback : .ambient
        try? AVAudioSession.sharedInstance().setCategory(category, options: [.mixWithOthers])
        // 通知を使うアプリだけ（app.json の "notifications"・GameNotifier.swift）
        GameNotifier.shared.start()
        #if canImport(GoogleMobileAds)
        // ごほうび動画の広告を使うアプリだけ（app.json の "ads"・GameAds.swift）。画面が出るのを待たせない
        Task { @MainActor in GameAds.shared.start() }
        #endif
    }

    var body: some Scene {
        WindowGroup {
            GameScreen()
        }
    }
}

struct GameScreen: View {
    var body: some View {
        ZStack {
            Color("GameBackground").ignoresSafeArea()
            if GameSettings.ignoresSafeArea {
                GameWebView().ignoresSafeArea()
            } else {
                GameWebView()
            }
        }
        .statusBarHidden(true)
        .persistentSystemOverlays(.hidden)
        .defersSystemGestures(on: .all)
    }
}

enum GameSettings {
    private static let info = Bundle.main.infoDictionary ?? [:]

    static var entry: String { info["GameEntry"] as? String ?? "Game/index.html" }

    static var langGlobals: [String] { info["GameLangGlobals"] as? [String] ?? [] }

    static var ignoresSafeArea: Bool { (info["GameSafeArea"] as? String) == "ignore" }

    /// app.json の "origin": "scheme"：ゲームを file:// ではなく kobo://localhost/ で開く（GameSchemeHandler.swift）
    static var servesFromScheme: Bool { (info["GameOrigin"] as? String) == "scheme" }

    /// Game Center のリーダーボードの ID（app.json の gameCenter.leaderboard）。ないアプリは Game Center を使わない
    static var leaderboardID: String? { nonEmpty(info["GameLeaderboardID"]) }

    /// Game Center を使うか（ゲームの gamecenter.json か app.json の gameCenter があるアプリ。実績だけのアプリも）
    static var gameCenter: Bool { (info["GameCenter"] as? Bool) == true || leaderboardID != nil }

    /// 音の扱い（app.json の "audio"）："ambient"（ふつう・消音スイッチに従う）か "playback"（消音スイッチでも鳴る）
    static var audio: String { info["GameAudio"] as? String ?? "ambient" }

    /// 通知を使うか（app.json の "notifications"。window.APP_NOTIFY_SET）
    static var notifications: Bool { (info["GameNotify"] as? Bool) == true }

    /// 画面を消さないしくみを使うか（app.json の "keepAwake"。window.APP_KEEP_AWAKE）
    static var keepAwake: Bool { (info["GameKeepAwake"] as? Bool) == true }

    /// 画像つきの共有を使うか（app.json の "shareImage"。window.APP_SHARE_IMAGE・12/15 星屑テラリウム）
    static var shareImage: Bool { (info["GameShareImage"] as? Bool) == true }

    /// iPad の窓の最小の幅（app.json の "minWindowWidth"。0＝決めない）
    static var minWindowWidth: CGFloat { CGFloat((info["GameMinWindowWidth"] as? NSNumber)?.doubleValue ?? 0) }

    /// 起動の守りを使うか（app.json の "launchGuard"・12/17 むかいの席。GameWebView.swift の guarded）
    static var launchGuard: Bool { (info["GameLaunchGuard"] as? Bool) == true }

    /// 共有の文のあとに足すストアの URL（app.json の storeUrl。公開のあとに入れる）
    static var storeURL: String? { nonEmpty(info["GameStoreURL"]) }

    private static func nonEmpty(_ v: Any?) -> String? {
        guard let s = (v as? String)?.trimmingCharacters(in: .whitespaces), !s.isEmpty else { return nil }
        return s
    }

    /// ゲームが気持ちよく見える大きさ（CSS の px）。iPad など大きい画面では、これが画面いっぱいになるよう拡大する
    static var fitSize: CGSize? {
        guard let parts = info["GameFitSize"] as? [NSNumber], parts.count == 2 else { return nil }
        return CGSize(width: parts[0].doubleValue, height: parts[1].doubleValue)
    }
}
