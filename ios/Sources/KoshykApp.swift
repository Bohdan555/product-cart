import SwiftUI

@main
struct KoshykApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) private var delegate     // сповіщення (APNs)

    init() {
        // фото страв — у кеші телефона: колода й рецепти відкриваються одразу
        URLCache.shared = URLCache(memoryCapacity: 64 << 20, diskCapacity: 512 << 20)
    }

    var body: some Scene {
        WindowGroup { RootView() }
    }
}

/// Нативне нижнє меню: Рецепти · Готуємо · Профіль. Ще не переписані екрани — сайт усередині (WebScreen).
struct RootView: View {
    @State private var tab = Int(UserDefaults.standard.string(forKey: "tab") ?? "") ?? 1   // `-tab 0` — для знімків

    var body: some View {
        TabView(selection: $tab) {
            Stack(root: .recipes)
                .tabItem { Label("Рецепти", systemImage: "book.closed") }
                .tag(0)
            Stack(root: .home, start: launchRoute(), takesPush: true)
                .tabItem { Label("Готуємо", systemImage: "frying.pan") }
                .tag(1)
            Stack(root: .profile)
                .tabItem { Label("Профіль", systemImage: "person") }
                .tag(2)
        }
        .tint(.primary)
        .onChange(of: Push.shared.pending) { _, r in if r != nil { tab = 1 } }   // торкнули сповіщення — у «Готуємо»
    }

    /// Для знімків у Codemagic: `-deck "have=…"` — одразу колода, `-recipe borscht` — одразу рецепт.
    private func launchRoute() -> Route? {
        let d = UserDefaults.standard
        if let q = d.string(forKey: "deck") { return .deck(Config.url("/today/dishes?" + q)) }
        if let id = d.string(forKey: "recipe") { return .recipe(id: id, people: nil, buy: nil) }
        if d.bool(forKey: "today") { return .today }
        if d.bool(forKey: "tastes") { return .tastes }
        if let path = d.string(forKey: "route") { return Route.from(Config.url(path)) }   // `-route /silpo` тощо
        if d.bool(forKey: "week") { return .week(cart: d.bool(forKey: "cart")) }
        return nil
    }
}

/// Екрани, які вже нативні. Посилання сайту на них перехоплюються (WebScreen) і відкриваються тут.
enum Route: Hashable {
    case today
    case tastes
    case silpo
    case dishes
    case pantry
    case register
    case notify
    case week(cart: Bool)
    case deck(URL)
    case recipe(id: String, people: Int?, buy: URL?)
    case web(URL)

    static func from(_ url: URL) -> Route? {
        guard url.host == Config.base.host, !(url.query ?? "").contains("native=0") else { return nil }
        let parts = url.path.split(separator: "/").map(String.init)
        let n = URLComponents(url: url, resolvingAgainstBaseURL: true)?.queryItems?.first(where: { $0.name == "n" })?.value.flatMap(Int.init)
        if url.path == "/today" { return .today }
        if url.path == "/tastes" { return .tastes }
        if url.path == "/dishes" { return .dishes }
        if url.path == "/register" { return .register }
        if url.path == "/notify" { return .notify }
        if url.path == "/pantry" || url.path == "/fridge" { return .pantry }
        if url.path == "/silpo", !(url.query ?? "").contains("error=") { return .silpo }
        if url.path == "/menu" { return .week(cart: false) }
        if url.path == "/buy" { return .week(cart: true) }
        if url.path == "/today/dishes" { return .deck(url) }
        if parts.count == 2, parts[0] == "cook", parts[1] != "done" { return .recipe(id: parts[1], people: n, buy: nil) }
        if parts.count == 3, parts[0] == "today", parts[1] == "dish" { return .recipe(id: parts[2], people: n, buy: url) }
        return nil
    }
}

/// Вкладка: сайт у корені, нативні екрани й інші сторінки — поверх (свайп від краю — назад).
struct Stack: View {
    enum Root { case web(String), recipes, home, profile }
    let root: Root
    var start: Route? = nil
    /// сюди відкриваються екрани зі сповіщень
    var takesPush = false
    @State private var routes: [Route] = []

    var body: some View {
        NavigationStack(path: $routes) {
            rootView
                .navigationDestination(for: Route.self) { route in
                    switch route {
                    case .today:
                        TodayView(open: push)
                    case .tastes:
                        TastesView()
                    case .silpo:
                        SilpoView(open: push)
                    case .dishes:
                        MyDishesView(open: push)
                    case .pantry:
                        PantryView(open: push)
                    case .register:
                        RegisterView()
                    case .notify:
                        NotifyView()
                    case .week(let cart):
                        WeekView(cart: cart, open: push)
                    case .deck(let url):
                        DeckView(url: url, openRecipe: { u in push(Route.from(u) ?? .web(u)) })
                    case .recipe(let id, let people, let buy):
                        RecipeView(id: id, people: people, buyURL: buy, open: push)
                    case .web(let url):
                        WebScreen(url: url, onRoute: push)
                            .background(Theme.bg.ignoresSafeArea())
                            .navigationBarTitleDisplayMode(.inline)
                    }
                }
        }
        .onAppear {
            if routes.isEmpty, let start { routes = [start] }
            takePush()
        }
        .onChange(of: Push.shared.pending) { _, _ in takePush() }
    }

    @ViewBuilder
    private var rootView: some View {
        switch root {
        case .web(let path):
            WebScreen(url: Config.url(path), onRoute: push)
                .background(Theme.bg.ignoresSafeArea())
                .toolbar(.hidden, for: .navigationBar)
        case .recipes:
            RecipesView(open: push)
        case .home:
            HomeView(open: push)
                .toolbar(.hidden, for: .navigationBar)
        case .profile:
            ProfileView(open: push)
        }
    }

    private func push(_ r: Route) { routes.append(r) }

    private func takePush() {
        guard takesPush, let r = Push.shared.pending else { return }
        Push.shared.pending = nil
        routes.append(r)
    }
}
