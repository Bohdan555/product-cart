import SwiftUI

struct RecipeItem: Decodable, Identifiable, Hashable {
    let id: String
    let title: String
    let emoji: String
    let minutes: Int
    let photo: String?
    var liked: Bool
    let shareUrl: String?
    var label: String? = nil
}

struct RecipeRow: Decodable, Identifiable {
    let title: String
    let f: String
    let items: [RecipeItem]
    var id: String { f }
}

struct RecipesResponse: Decodable {
    let csrf: String
    let guest: Bool
    let q: String
    let f: String
    let ftitle: String
    let liked: [RecipeItem]
    let queue: [RecipeItem]
    let rows: [RecipeRow]
    let mine: [RecipeItem]
    let results: [RecipeItem]?
}

/// «Рецепти»: дані з GET /api/v1/recipes (той самий розрахунок, що й сторінка сайту).
@Observable
@MainActor
final class RecipesModel {
    var data: RecipesResponse?
    var query = ""
    var filter = ""
    var error: String?
    private var loadTask: Task<Void, Never>?

    func load() async {
        var q: [URLQueryItem] = []
        if !query.isEmpty { q.append(URLQueryItem(name: "q", value: query)) }
        if !filter.isEmpty { q.append(URLQueryItem(name: "f", value: filter)) }
        do {
            data = try await API.get("/api/v1/recipes", query: q)
            error = nil
        } catch {
            if data == nil { self.error = "Не вдалося завантажити рецепти. Перевірте інтернет." }
        }
    }

    /// Пошук — з невеликою паузою, щоб не смикати сервер на кожну літеру.
    func search(_ text: String) {
        query = text
        loadTask?.cancel()
        loadTask = Task {
            try? await Task.sleep(for: .milliseconds(300))
            if !Task.isCancelled { await load() }
        }
    }

    func show(filter f: String) {
        filter = f
        Task { await load() }
    }

    func toggleLike(_ item: RecipeItem) {
        guard let d = data else { return }
        let csrf = d.csrf
        Task {
            await API.post("/menu/like", ["csrf": csrf, "id": item.id])
            await load()       // улюблені одразу оновлюються (і рядок «Улюблені»)
        }
    }
}

struct RecipesView: View {
    @State private var model = RecipesModel()
    var open: (Route) -> Void

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 22) {
                actions
                if let d = model.data {
                    if let results = d.results {
                        header(d.ftitle, action: "Усі") { model.show(filter: ""); model.search("") }
                        grid(results)
                        if results.isEmpty {
                            Text("Нічого не знайшли. Спробуйте іншу назву чи продукт.").foregroundStyle(.secondary)
                        }
                    } else {
                        section("Улюблені", items: d.liked, f: "fav",
                                empty: "Зберігайте рецепти закладкою — вони будуть тут.")
                        if !d.queue.isEmpty { section("На черзі", items: d.queue, f: nil, empty: nil) }
                        ForEach(d.rows) { row in section(row.title, items: row.items, f: row.f, empty: nil) }
                        if !d.mine.isEmpty { section("Мої рецепти", items: d.mine, f: "mine", empty: nil) }
                    }
                } else if let err = model.error {
                    VStack(spacing: 14) {
                        Text(err)
                        Button("Спробувати ще") { Task { await model.load() } }.buttonStyle(.borderedProminent).tint(.primary)
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.top, 40)
                } else {
                    ProgressView().frame(maxWidth: .infinity).padding(.top, 60)
                }
            }
            .padding(.horizontal, 16)
            .padding(.bottom, 24)
        }
        .background(Theme.bg.ignoresSafeArea())
        .navigationTitle("Рецепти")
        .toolbar {          // шапка «КОШИК» із кошиком-персонажем — над великим заголовком, як на сайті
            ToolbarItem(placement: .topBarLeading) { Text("КОШИК").font(.system(size: 20)).tracking(2) }
            ToolbarItem(placement: .topBarTrailing) {
                Button { open(.week(cart: true)) } label: { BasketMascot(count: CartBadge.shared.n) }
                    .buttonStyle(PressStyle())
            }
        }
        .task { await CartBadge.shared.refresh() }
        .searchable(text: Binding(get: { model.query }, set: { model.search($0) }), prompt: "Назва або інгредієнт")
        .refreshable { await model.load() }
        .task { if model.data == nil { await model.load() } }
    }

    private var actions: some View {
        HStack(spacing: 10) {
            pill("Свій рецепт", symbol: "plus") { open(.dishes) }
            pill("З інтернету", symbol: "link") { open(.dishes) }
        }
    }

    private func pill(_ title: String, symbol: String, run: @escaping () -> Void) -> some View {
        Button(action: run) {
            Label(title, systemImage: symbol)
                .font(.subheadline.weight(.medium))
                .frame(maxWidth: .infinity, minHeight: 46)
                .overlay(Capsule().strokeBorder(Color.primary.opacity(0.18)))
        }
        .buttonStyle(.plain)
    }

    private func header(_ title: String, action: String?, run: (() -> Void)? = nil) -> some View {
        HStack(alignment: .firstTextBaseline) {
            Text(title).font(.system(size: 26, weight: .light))
            Spacer()
            if let action, let run {
                Button(action: run) { HStack(spacing: 2) { Text(action); Image(systemName: "chevron.right") } }
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
            }
        }
    }

    @ViewBuilder
    private func section(_ title: String, items: [RecipeItem], f: String?, empty: String?) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            header(title, action: f != nil && !items.isEmpty ? "Усі" : nil) { if let f { model.show(filter: f) } }
            if items.isEmpty, let empty {
                Text(empty).foregroundStyle(.secondary)
            } else {
                ScrollView(.horizontal, showsIndicators: false) {
                    LazyHStack(alignment: .top, spacing: 14) {
                        ForEach(items) { tile($0).frame(width: 152) }
                    }
                    .scrollTargetLayout()
                }
                .scrollTargetBehavior(.viewAligned)
                .contentMargins(.horizontal, 0)
            }
        }
    }

    private func grid(_ items: [RecipeItem]) -> some View {
        LazyVGrid(columns: [GridItem(.flexible(), spacing: 14), GridItem(.flexible(), spacing: 14)], spacing: 18) {
            ForEach(items) { tile($0) }
        }
    }

    private func tile(_ r: RecipeItem) -> some View {
        Button { open(.recipe(id: r.id, people: nil, buy: nil)) } label: {
            VStack(alignment: .leading, spacing: 8) {
                GeometryReader { g in
                    Remote(url: r.photo, emoji: r.emoji)
                        .frame(width: g.size.width, height: g.size.height)
                        .clipShape(RoundedRectangle(cornerRadius: g.size.width * 0.26, style: .continuous))
                }
                .aspectRatio(3 / 4, contentMode: .fit)
                .overlay(alignment: .topTrailing) {
                    if let s = r.shareUrl, let u = URL(string: s) {
                        ShareLink(item: u, subject: Text(r.title)) {
                            Image(systemName: "square.and.arrow.up")
                                .font(.system(size: 14, weight: .medium))
                                .frame(width: 38, height: 38)
                                .background(.ultraThinMaterial, in: Circle())
                        }
                        .padding(4)
                        .accessibilityLabel("Поділитися")
                    }
                }
                HStack(alignment: .top) {
                    VStack(alignment: .leading, spacing: 2) {
                        if let label = r.label { Text(label).font(.caption).foregroundStyle(.orange) }
                        Text(r.title).font(.body).lineLimit(2).multilineTextAlignment(.leading)
                        Text("\(r.minutes) хв").font(.footnote).foregroundStyle(.secondary)
                    }
                    Spacer(minLength: 4)
                    Button { model.toggleLike(r) } label: {
                        Image(systemName: r.liked ? "bookmark.fill" : "bookmark").frame(width: 32, height: 32)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(r.liked ? "Прибрати з улюблених" : "Зберегти в улюблені")
                }
            }
            .foregroundStyle(.primary)
        }
        .buttonStyle(PressStyle())
    }
}
