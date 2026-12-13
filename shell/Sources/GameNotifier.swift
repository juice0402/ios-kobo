// 通知（app.json の "notifications": true のアプリだけ。12/11 むかいの席）。
// ゲームの window.APP_NOTIFY_SET(list) で、先の通知の予約を全部入れかえる（空なら全部消す）。
//   list＝[{ id, at（ミリ秒・壁の時計）, title, body }]
// はじめて空でない list が来たときに、iOS の通知の許可を聞く（断られたら何もしない）。
// アプリが前にいるあいだは出さない（ゲームの中に鈴とひとことがあるため）。アプリが前に出たら、届いた通知は片づける。
// 通知を使わないアプリでは何もしない（delegate も置かない）。

import UIKit
import UserNotifications

final class GameNotifier: NSObject, UNUserNotificationCenterDelegate {
    static let shared = GameNotifier()

    /// iOS は1つのアプリにつき予約 64 こまで
    private static let limit = 60
    private static let prefix = "game-"

    private var center: UNUserNotificationCenter { .current() }
    private var latest: [[String: Any]] = []
    private var asking = false

    /// アプリの起動のとき（GameApp.init）。通知を使うアプリだけ
    func start() {
        guard GameSettings.notifications else { return }
        center.delegate = self
        NotificationCenter.default.addObserver(self, selector: #selector(becameActive),
                                               name: UIApplication.didBecomeActiveNotification, object: nil)
    }

    @objc private func becameActive() {
        center.removeAllDeliveredNotifications()
    }

    /// ゲームから（GameBridge）。いちばん新しい list だけを覚えておき、許可のようすを見てから入れる
    func set(_ list: [[String: Any]]) {
        guard GameSettings.notifications else { return }
        latest = list
        center.getNotificationSettings { settings in
            let status = settings.authorizationStatus
            DispatchQueue.main.async { self.apply(status) }
        }
    }

    private func apply(_ status: UNAuthorizationStatus) {
        switch status {
        case .authorized, .provisional, .ephemeral:
            schedule(latest)
        case .notDetermined:
            guard !latest.isEmpty, !asking else { return }
            asking = true
            center.requestAuthorization(options: [.alert, .sound]) { _, _ in
                self.center.getNotificationSettings { settings in
                    let now = settings.authorizationStatus
                    DispatchQueue.main.async {
                        self.asking = false
                        if now != .notDetermined { self.apply(now) }
                    }
                }
            }
        default:   // 断られた・止められた
            center.removeAllPendingNotificationRequests()
        }
    }

    private func schedule(_ list: [[String: Any]]) {
        center.removeAllPendingNotificationRequests()
        let now = Date()
        var count = 0
        for (i, item) in list.enumerated() where count < Self.limit {
            guard let ms = (item["at"] as? NSNumber)?.doubleValue, ms.isFinite else { continue }
            let at = Date(timeIntervalSince1970: ms / 1000)
            guard at.timeIntervalSince(now) >= 1 else { continue }
            let content = UNMutableNotificationContent()
            content.title = item["title"] as? String ?? ""
            content.body = item["body"] as? String ?? ""
            guard !content.title.isEmpty || !content.body.isEmpty else { continue }
            content.sound = .default
            // 壁の時計で決める（タスクの時刻。時刻の設定が変わっても、その時刻に出る）
            let parts = Calendar.current.dateComponents([.year, .month, .day, .hour, .minute, .second], from: at)
            let trigger = UNCalendarNotificationTrigger(dateMatching: parts, repeats: false)
            let id = Self.prefix + (item["id"] as? String ?? String(i))
            center.add(UNNotificationRequest(identifier: id, content: content, trigger: trigger))
            count += 1
        }
    }

    // アプリが前にいるあいだは出さない
    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([])
    }
}
