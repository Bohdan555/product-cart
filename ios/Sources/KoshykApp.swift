import SwiftUI

@main
struct KoshykApp: App {
    init() {
        // фото страв — у кеші телефона: колода відкривається одразу
        URLCache.shared = URLCache(memoryCapacity: 64 << 20, diskCapacity: 512 << 20)
    }

    var body: some Scene {
        WindowGroup { RootView() }
    }
}

/// Нативне нижнє меню: Рецепти · Готуємо · Профіль. Ще не переписані екрани — сайт усередині (WebScreen).
struct RootView: View {
    @State private var tab = 1

    var body: some View {
        TabView(selection: $tab) {
            WebTab(path: "/recipes")
                .tabItem { Label("Рецепти", systemImage: "book.closed") }
                .tag(0)
            CookTab()
                .tabItem { Label("Готуємо", systemImage: "frying.pan") }
                .tag(1)
            WebTab(path: "/me")
                .tabItem { Label("Профіль", systemImage: "person") }
                .tag(2)
        }
        .tint(.primary)
    }
}

enum Route: Hashable {
    case deck(URL)
    case web(URL)
}

/// «Готуємо»: головна й «Що є вдома» — сайт; колода «Що приготувати» — нативна; рецепт — поки сайт.
struct CookTab: View {
    @State private var routes: [Route] = []

    var body: some View {
        NavigationStack(path: $routes) {
            WebScreen(url: Config.url("/"), onDeck: { routes.append(.deck($0)) })
                .background(Theme.bg.ignoresSafeArea())
                .toolbar(.hidden, for: .navigationBar)
                .navigationDestination(for: Route.self) { route in
                    switch route {
                    case .deck(let url):
                        DeckView(url: url, openRecipe: { routes.append(.web($0)) })
                    case .web(let url):
                        WebScreen(url: url, onDeck: { routes.append(.deck($0)) })
                            .background(Theme.bg.ignoresSafeArea())
                            .navigationBarTitleDisplayMode(.inline)
                    }
                }
        }
        .onAppear {
            // для знімків у Codemagic: запуск з `-deck "have=…&t=…"` відкриває колоду одразу
            if routes.isEmpty, let q = UserDefaults.standard.string(forKey: "deck") {
                routes = [.deck(Config.url("/today/dishes?" + q))]
            }
        }
    }
}

struct WebTab: View {
    let path: String

    var body: some View {
        NavigationStack {
            WebScreen(url: Config.url(path))
                .background(Theme.bg.ignoresSafeArea())
                .toolbar(.hidden, for: .navigationBar)
        }
    }
}
