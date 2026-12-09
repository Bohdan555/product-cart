import SwiftUI
import UserNotifications

@main
struct KoshykApp: App {
    init() {
        // фото страв — у кеші телефона: колода й рецепти відкриваються одразу
        URLCache.shared = URLCache(memoryCapacity: 64 << 20, diskCapacity: 512 << 20)
        UNUserNotificationCenter.current().delegate = NotificationDelegate.shared   // сповіщення таймера й при відкритому застосунку
        Timers.shared.cleanUp()
        // для знімків у Codemagic: `-demoTimer 12` — запустити таймер на 12 хв (Dynamic Island)
        if let m = Int(UserDefaults.standard.string(forKey: "demoTimer") ?? "") {
            Timers.shared.start(dish: "Борщ зі свининою", emoji: "🍲", label: "Крок 2 · Варіть до м'якості", step: 1, minutes: m, ask: false)
        }
    }

    var body: some Scene {
        WindowGroup {
            RootView()
                // Universal Links: посилання на сайт (запрошення в сім'ю /f/…, рецепт, меню) відкривають застосунок
                .onContinueUserActivity(NSUserActivityTypeBrowsingWeb) { a in
                    if let u = a.webpageURL { DeepLinks.shared.open(u) }
                }
                .onOpenURL { DeepLinks.shared.open($0) }
        }
    }
}

/// Посилання ззовні → екран на вкладці «Готуємо»: нативний, якщо є (Route.from), інакше — сторінка сайту.
@MainActor
final class DeepLinks: ObservableObject {
    static let shared = DeepLinks()
    @Published var route: Route?
    @Published var tick = 0

    func open(_ url: URL) {
        guard url.host == Config.base.host else { return }
        route = Route.from(url) ?? .web(url)
        tick += 1
    }
}

/// Нативне нижнє меню: Рецепти · Готуємо · Профіль. Ще не переписані екрани — сайт усередині (WebScreen).
struct RootView: View {
    @State private var tab = Int(UserDefaults.standard.string(forKey: "tab") ?? "") ?? 1   // `-tab 0` — для знімків
    @ObservedObject private var links = DeepLinks.shared

    var body: some View {
        TabView(selection: $tab) {
            Stack(root: .recipes)
                .tabItem { Label("Рецепти", systemImage: "book.closed") }
                .tag(0)
            Stack(root: .home, start: launchRoute(), takesLinks: true)
                .tabItem { Label("Готуємо", systemImage: "frying.pan") }
                .tag(1)
            Stack(root: .profile)
                .tabItem { Label("Профіль", systemImage: "person") }
                .tag(2)
        }
        .tint(.primary)
        .onChange(of: links.tick) { _, _ in tab = 1 }   // посилання ззовні — на «Готуємо»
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
    case family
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
        if url.path == "/family" { return .family }
        if url.path == "/pantry" || url.path == "/fridge" { return .pantry }
        if url.path == "/silpo", !(url.query ?? "").contains("error=") { return .silpo }
        if url.path == "/menu" { return .week(cart: false) }
        if url.path == "/buy" { return .week(cart: true) }
        if url.path == "/today/dishes" { return .deck(url) }
        if parts.count == 2, parts[0] == "cook", parts[1] != "done" { return .recipe(id: parts[1], people: n, buy: nil) }
        if parts.count == 3, parts[0] == "today", parts[1] == "dish" { return .recipe(id: parts[2], people: n, buy: url) }
        return nil
    }

    /// Сторінка сайту, яку треба показати саме сайтом (напр. страва з кнопкою «Сільпо»), — без перехоплення.
    static func webOnly(_ url: URL) -> URL {
        guard var c = URLComponents(url: url, resolvingAgainstBaseURL: true) else { return url }
        let items = c.queryItems ?? []
        c.queryItems = items + [URLQueryItem(name: "native", value: "0")]
        return c.url ?? url
    }
}

/// Вкладка: сайт у корені, нативні екрани й інші сторінки — поверх (свайп від краю — назад).
struct Stack: View {
    enum Root { case web(String), recipes, home, profile }
    let root: Root
    var start: Route? = nil
    var takesLinks = false                                   // лише «Готуємо» відкриває посилання ззовні
    @ObservedObject private var links = DeepLinks.shared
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
                    case .family:
                        FamilyView(open: push)
                    case .week(let cart):
                        WeekView(cart: cart, open: push)
                    case .deck(let url):
                        DeckView(url: url, openRecipe: { u in push(Route.from(u) ?? .web(u)) })
                    case .recipe(let id, let people, let buy):
                        RecipeView(id: id, people: people, buyURL: buy, openWeb: { push(.web(Route.webOnly($0))) })
                    case .web(let url):
                        WebScreen(url: url, onRoute: push)
                            .background(Theme.bg.ignoresSafeArea())
                            .navigationBarTitleDisplayMode(.inline)
                    }
                }
        }
        .onAppear {
            if takesLinks, let r = links.route { routes = [r]; links.route = nil }   // застосунок запустили посиланням
            else if routes.isEmpty, let start { routes = [start] }
        }
        .onChange(of: links.tick) { _, _ in
            if takesLinks, let r = links.route { routes = [r]; links.route = nil }   // посилання, коли застосунок уже відкритий
        }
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
}
