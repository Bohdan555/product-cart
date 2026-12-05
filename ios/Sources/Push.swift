import SwiftUI
import UIKit
import UserNotifications

/// Нативні сповіщення (APNs). Людина вмикає їх у «Сповіщеннях» → дозвіл iPhone → токен пристрою → POST /api/v1/push/apns.
/// Дотик по сповіщенню відкриває екран з поля "url" (на вкладці «Готуємо»).
@Observable
@MainActor
final class Push {
    static let shared = Push()

    /// екран зі сповіщення, яке торкнули; забирає вкладка «Готуємо»
    var pending: Route?
    private(set) var token: String?
    /// людина вимкнула сповіщення в застосунку (дозвіл iPhone лишається — просто не надсилаємо токен)
    private var off: Bool {
        get { UserDefaults.standard.bool(forKey: "push.off") }
        set { UserDefaults.standard.set(newValue, forKey: "push.off") }
    }

    /// Запуск застосунку: дозвіл уже є — оновлюємо токен (Apple може його змінити).
    func refresh() async {
        let s = await UNUserNotificationCenter.current().notificationSettings()
        if s.authorizationStatus == .authorized, !off { UIApplication.shared.registerForRemoteNotifications() }
    }

    /// «На телефон» → увімкнути. false — людина не дозволила (тоді лише через Параметри iPhone).
    func enable() async -> Bool {
        off = false
        let ok = (try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge])) ?? false
        if ok { UIApplication.shared.registerForRemoteNotifications() }
        return ok
    }

    func disable() async {
        off = true
        guard let token, let me: MeResponse = try? await API.get("/api/v1/me", query: []), !me.guest else { return }
        await API.post("/api/v1/push/apns", ["csrf": me.csrf, "token": token, "remove": "1"])
    }

    /// Токен від Apple (AppDelegate) або повторне надсилання після входу: сервер прив'язує телефон до людини.
    func send(_ token: String? = nil) async {
        if let token { self.token = token }
        guard let t = self.token, !off,
              let me: MeResponse = try? await API.get("/api/v1/me", query: []), !me.guest else { return }
        #if DEBUG
        let sandbox = "1"           // збірка з Xcode — тестове середовище Apple
        #else
        let sandbox = "0"
        #endif
        await API.post("/api/v1/push/apns", ["csrf": me.csrf, "token": t, "sandbox": sandbox])
    }

    func open(_ path: String) {
        guard path != "/" else { return }               // просто відкрити застосунок
        let url = Config.url(path)
        pending = Route.from(url) ?? .web(url)
    }
}

/// Системні події застосунку: токен для сповіщень і дотик по сповіщенню.
final class AppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        Task { @MainActor in await Push.shared.refresh() }
        NotificationCenter.default.addObserver(forName: .koshykAuth, object: nil, queue: .main) { _ in
            Task { @MainActor in await Push.shared.send() }        // увійшли — телефон тепер сповіщає цю людину
        }
        return true
    }

    func application(_ application: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data) {
        let hex = deviceToken.map { String(format: "%02x", $0) }.joined()
        Task { @MainActor in await Push.shared.send(hex) }
    }

    func application(_ application: UIApplication, didFailToRegisterForRemoteNotificationsWithError error: Error) {
        print("Кошик: APNs недоступні: \(error)")
    }

    // застосунок відкритий — показуємо банер, як зазвичай
    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification) async
        -> UNNotificationPresentationOptions {
        [.banner, .sound, .list]
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse) async {
        let path = response.notification.request.content.userInfo["url"] as? String ?? "/"
        await MainActor.run { Push.shared.open(path) }
    }
}
