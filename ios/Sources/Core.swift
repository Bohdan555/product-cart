import SwiftUI
import UIKit
import WebKit

/// Адреса сервера (той самий Python-сервер, що й для сайту) і позначка застосунку в User-Agent.
enum Config {
    static let base = URL(string: "https://my-product-cart-ua.vercel.app")!
    /// Сайт бачить «KoshykApp/…» → клас .in-app (ховає вхід Google, встановлення, веб-сповіщення);
    /// «KoshykNative/…» → клас .native-tabs (ховає своє нижнє меню — у застосунку воно нативне).
    static let appName = "KoshykApp/2.0 KoshykNative/1"

    static func url(_ pathAndQuery: String) -> URL {
        URL(string: pathAndQuery, relativeTo: base)?.absoluteURL ?? base
    }
}

/// Кольори «Кошик 2026» (як на сайті): фон, текст, головна дія.
enum Theme {
    static let bg = Color("LaunchBg")
    static let onPhoto = Color(red: 0.94, green: 0.93, blue: 0.92)
}

/// Нативне: вібровідгук, системне меню «Поділитися», відкриття зовнішніх посилань (оплата «Сільпо» — у його застосунку).
@MainActor
enum Native {
    static func haptic(_ style: UIImpactFeedbackGenerator.FeedbackStyle = .light) {
        UIImpactFeedbackGenerator(style: style).impactOccurred()
    }

    static func share(text: String?, url: URL?) {
        var items: [Any] = []
        if let text, !text.isEmpty { items.append(text) }
        if let url { items.append(url) }
        guard !items.isEmpty, let top = topController() else { return }
        let vc = UIActivityViewController(activityItems: items, applicationActivities: nil)
        vc.popoverPresentationController?.sourceView = top.view
        top.present(vc, animated: true)
    }

    static func open(_ url: URL) {
        UIApplication.shared.open(url)
    }

    static func topController() -> UIViewController? {
        let scene = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.first
        var vc = scene?.windows.first(where: { $0.isKeyWindow })?.rootViewController ?? scene?.windows.first?.rootViewController
        while let presented = vc?.presentedViewController { vc = presented }
        return vc
    }
}

/// Куки спільні для вебвкладок (WKWebView) і нативних запитів (URLSession): вхід, гостьовий профіль, csrf.
@MainActor
enum Cookies {
    static func pull() async {
        let all = await WKWebsiteDataStore.default().httpCookieStore.allCookies()
        for c in all { HTTPCookieStorage.shared.setCookie(c) }
    }

    static func push() async {
        let store = WKWebsiteDataStore.default().httpCookieStore
        let host = Config.base.host ?? ""
        for c in HTTPCookieStorage.shared.cookies ?? [] where host.hasSuffix(c.domain.trimmingCharacters(in: CharacterSet(charactersIn: "."))) {
            await store.setCookie(c)
        }
    }
}
