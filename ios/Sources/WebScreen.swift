import SwiftUI
import WebKit

/// Міст між сайтом і застосунком. Сайт уже вміє працювати з нативними «плагінами» (window.Capacitor.Plugins —
/// так було в оболонці) — підставляємо ті самі імена: Share, Haptics, AppLauncher. Плюс: перехід на колоду
/// екранів, уже переписаних на SwiftUI (колода, рецепт), перехоплюємо й показуємо нативні.
private let bridgeJS = #"""
(function () {
  var h = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.koshyk; if (!h) return;
  function call(kind, o) { h.postMessage({ kind: kind, o: o || {} }); return Promise.resolve({}); }
  window.Capacitor = { isNativePlatform: function () { return true; }, Plugins: {
    Share: { share: function (o) { return call('share', o); } },
    Haptics: { impact: function (o) { return call('haptic', o); } },
    AppLauncher: { openUrl: function (o) { return call('open', o); } } } };
  var NATIVE = /^\/(register$|notify$|family$|today$|tastes$|silpo$|dishes$|pantry$|fridge$|menu$|buy$|today\/dishes$|cook\/(?!done$)[\w-]+$|today\/dish\/[\w-]+$)/;   // екрани, вже переписані на SwiftUI
  document.addEventListener('turbo:before-visit', function (e) {
    try { var u = new URL(e.detail.url, location.href);
      if (u.origin === location.origin && NATIVE.test(u.pathname)) { e.preventDefault(); call('route', { url: u.href }); } } catch (x) {}
  });
})();
"""#

@MainActor
final class WebBridge: NSObject, WKScriptMessageHandler, WKNavigationDelegate, WKUIDelegate {
    var onRoute: (Route) -> Void = { _ in }
    var authObserver: NSObjectProtocol?
    /// сторінки, на яких вбудоване вікно має закритись (напр. вхід у «Сільпо» завершився й сайт веде на /silpo)
    var stopAt: [String] = []
    var onStop: (URL) -> Void = { _ in }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let body = message.body as? [String: Any], let kind = body["kind"] as? String else { return }
        let o = body["o"] as? [String: Any] ?? [:]
        switch kind {
        case "share":
            Native.share(text: (o["text"] as? String) ?? (o["title"] as? String), url: (o["url"] as? String).flatMap(URL.init(string:)))
        case "haptic":
            Native.haptic((o["style"] as? String) == "MEDIUM" ? .medium : .light)
        case "open":
            if let s = o["url"] as? String, let u = URL(string: s) { Native.open(u) }
        case "route":
            if let s = o["url"] as? String, let u = URL(string: s), let r = Route.from(u) { onRoute(r) }
        default:
            break
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction) async -> WKNavigationActionPolicy {
        guard let url = navigationAction.request.url, let scheme = url.scheme else { return .allow }
        let main = navigationAction.targetFrame?.isMainFrame ?? true
        if url.host == Config.base.host {
            if main, stopAt.contains(url.path) { onStop(url); return .cancel }
            if main, let r = Route.from(url) { onRoute(r); return .cancel }
            return .allow
        }
        // чужий сайт: дотик по посиланню — назовні (оплата «Сільпо» відкриється в його застосунку);
        // переадресації й форми (вхід у «Сільпо») — усередині
        if main, ["http", "https"].contains(scheme), navigationAction.navigationType == .linkActivated {
            Native.open(url)
            return .cancel
        }
        if !["http", "https", "about", "blob", "data"].contains(scheme) {   // tel:, mailto:, застосунки
            Native.open(url)
            return .cancel
        }
        return .allow
    }

    // target="_blank" — назовні
    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let u = navigationAction.request.url { Native.open(u) }
        return nil
    }
}

/// Сторінка сайту всередині застосунку (вкладки «Рецепти», «Профіль», «Готуємо» до колоди, рецепт).
struct WebScreen: UIViewRepresentable {
    let url: URL
    var onRoute: (Route) -> Void = { _ in }
    var stopAt: [String] = []
    var onStop: (URL) -> Void = { _ in }

    func makeCoordinator() -> WebBridge { WebBridge() }

    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .default()
        config.applicationNameForUserAgent = Config.appName
        config.allowsInlineMediaPlayback = true
        config.userContentController.addUserScript(WKUserScript(source: bridgeJS, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        config.userContentController.add(context.coordinator, name: "koshyk")
        let web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = context.coordinator
        web.uiDelegate = context.coordinator
        web.allowsBackForwardNavigationGestures = true
        web.isOpaque = false
        web.backgroundColor = UIColor(named: "LaunchBg")
        web.scrollView.backgroundColor = UIColor(named: "LaunchBg")
        if #available(iOS 16.4, *) { web.isInspectable = true }
        let refresh = UIRefreshControl()
        refresh.addAction(UIAction { [weak web] _ in web?.reload(); refresh.endRefreshing() }, for: .valueChanged)
        web.scrollView.refreshControl = refresh
        context.coordinator.onRoute = onRoute
        context.coordinator.stopAt = stopAt
        context.coordinator.onStop = onStop
        context.coordinator.authObserver = NotificationCenter.default.addObserver(forName: .koshykAuth, object: nil, queue: .main) { [weak web] _ in
            MainActor.assumeIsolated { web?.reload() }      // увійшли чи вийшли в нативному профілі — сторінка з новими куками
        }
        web.load(URLRequest(url: url))
        return web
    }

    func updateUIView(_ web: WKWebView, context: Context) {
        context.coordinator.onRoute = onRoute
        context.coordinator.stopAt = stopAt
        context.coordinator.onStop = onStop
    }
}
