import SwiftUI

/// Стан колоди: дані з сервера, «не моє» (разом зі схожими), «назад», «готую».
@Observable
@MainActor
final class DeckModel {
    var cards: [DeckCard] = []
    var meals: [DeckMeal] = []
    var meal = ""
    var badge: String?
    var loading = true
    var error: String?
    private var csrf = ""
    private var query: [URLQueryItem]
    private var gone: [(card: DeckCard, similar: [DeckCard])] = []

    var canUndo: Bool { !gone.isEmpty }

    init(url: URL) {
        let items = URLComponents(url: url, resolvingAgainstBaseURL: true)?.queryItems ?? []
        query = items.filter { $0.name != "meal" }
        meal = items.first(where: { $0.name == "meal" })?.value ?? ""
    }

    func load() async {
        loading = true
        error = nil
        var q = query
        if !meal.isEmpty { q.append(URLQueryItem(name: "meal", value: meal)) }
        do {
            let d: DeckResponse
            do { d = try await API.deck(query: q) } catch { d = try await API.deck(query: q) }   // одна повторна спроба
            cards = d.cards
            meals = d.meals
            meal = d.meal
            badge = d.badge
            csrf = d.csrf
            gone = []
        } catch {
            self.error = "Не вдалося завантажити страви. Перевірте інтернет."
        }
        loading = false
    }

    func select(meal m: String) {
        guard m != meal else { return }
        meal = m
        Task { await load() }
    }

    /// «Не моє»: страву й схожі на неї ховаємо (сервер теж запам'ятовує на якийсь час).
    func reject(_ c: DeckCard) {
        let sim = cards.filter { $0.id != c.id && c.similar.contains($0.id) }
        cards.removeAll { $0.id == c.id || c.similar.contains($0.id) }
        gone.append((c, sim))
        let token = csrf
        Task { await API.post("/dish/snooze", ["csrf": token, "id": c.id]) }
    }

    func undo() {
        guard let last = gone.popLast() else { return }
        cards.insert(last.card, at: 0)
        cards.append(contentsOf: last.similar)
        let token = csrf
        Task { await API.post("/dish/snooze", ["csrf": token, "id": last.card.id, "undo": "1"]) }
    }

    /// «Готую»: сигнал смаку на сервер і адреса рецепта.
    func accept(_ c: DeckCard) -> URL {
        let token = csrf
        Task { await API.post("/recipe/vote", ["csrf": token, "id": c.id, "vote": "up", "src": "deck"]) }
        return Config.url(c.href)
    }
}

struct DeckView: View {
    @State private var model: DeckModel
    var openRecipe: (URL) -> Void

    @State private var drag: CGSize = .zero
    @State private var flying = false
    @State private var decisions = 0
    /// -1 / 1 — картку відтягли досить далеко, щоб відпустити й зарахувати «не моє» / «готую» (тоді — «клац»)
    @State private var armed = 0
    @State private var mealPick = ""

    init(url: URL, openRecipe: @escaping (URL) -> Void) {
        _model = State(initialValue: DeckModel(url: url))
        self.openRecipe = openRecipe
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Що приготувати")
                .font(.system(size: 34, weight: .light))
                .padding(.top, 4)
            if !model.meals.isEmpty {
                Picker("Що готуємо", selection: $mealPick) {
                    ForEach(model.meals) { Text($0.title).tag($0.id) }
                }
                .pickerStyle(.segmented)
                .onChange(of: mealPick) { _, m in model.select(meal: m) }
            }
            if let badge = model.badge {
                Text(badge)
                    .font(.footnote.weight(.semibold))
                    .padding(.horizontal, 12).padding(.vertical, 6)
                    .background(Capsule().fill(Color.primary.opacity(0.06)))
            }
            GeometryReader { geo in
                ZStack(alignment: .bottom) {
                    if model.loading && model.cards.isEmpty {
                        ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
                    } else if let err = model.error, model.cards.isEmpty {
                        message(err, action: "Спробувати ще") { Task { await model.load() } }
                    } else if model.cards.isEmpty {
                        message("Це всі страви для цього набору", action: model.canUndo ? "Повернути останню" : nil) { model.undo() }
                    } else {
                        stack(size: geo.size)
                        buttons.padding(.bottom, 24)
                    }
                }
            }
            .padding(.horizontal, 6)
            .padding(.bottom, 8)
        }
        .padding(.horizontal, 16)
        .background(Theme.bg.ignoresSafeArea())
        .navigationBarTitleDisplayMode(.inline)
        .sensoryFeedback(.impact(weight: .light), trigger: decisions)
        .sensoryFeedback(trigger: armed) { _, now in     // поріг свайпу: «клац» — відпустите й зарахується; назад — тихіше
            now != 0 ? .impact(weight: .medium, intensity: 0.9) : (flying ? nil : .impact(weight: .light, intensity: 0.4))
        }
        .task {
            if model.cards.isEmpty { await model.load() }
            mealPick = model.meal
        }
    }

    // MARK: колода

    private func stack(size: CGSize) -> some View {
        let shown = Array(model.cards.prefix(2).enumerated())
        let progress = min(1, abs(drag.width) / (size.width * 0.45))
        return ZStack {
            ForEach(shown.reversed(), id: \.element.id) { i, card in
                let top = i == 0
                CardView(card: card, lean: top ? max(-1, min(1, drag.width / 110)) : 0)
                    .frame(width: size.width, height: size.height)
                    .scaleEffect(top ? 1 : 0.95 + 0.05 * progress)
                    .offset(y: top ? 0 : 12 * (1 - progress))
                    .opacity(top ? 1 : 0.6 + 0.4 * progress)
                    .offset(top ? drag : .zero)
                    .rotationEffect(.degrees(top ? Double(drag.width / 20) : 0), anchor: .bottom)
                    .zIndex(top ? 1 : 0)
                    .allowsHitTesting(top && !flying)
                    .gesture(dragGesture(card, width: size.width))
                    .onTapGesture { open(card) }
            }
        }
    }

    /// Рішення — за тим, куди картка «долетіла б» за інерцією кидка (як у навику Apple), а не лише за відстанню.
    private func dragGesture(_ card: DeckCard, width: CGFloat) -> some Gesture {
        DragGesture(minimumDistance: 8)
            .onChanged { v in
                drag = CGSize(width: v.translation.width, height: v.translation.height * 0.3)
                let far = min(110, width * 0.28)
                let now = v.translation.width > far ? 1 : (v.translation.width < -far ? -1 : 0)
                if now != armed { armed = now }
            }
            .onEnded { v in
                armed = 0
                let far = min(110, width * 0.28)
                let projected = v.predictedEndTranslation.width
                if projected < -far || v.translation.width < -far {
                    fly(card, dir: -1)
                } else if projected > far || v.translation.width > far {
                    fly(card, dir: 1)
                } else {
                    withAnimation(.spring(response: 0.42, dampingFraction: 0.72)) { drag = .zero }
                }
            }
    }

    private func fly(_ card: DeckCard, dir: CGFloat) {
        guard !flying else { return }
        flying = true
        decisions += 1
        withAnimation(.easeIn(duration: 0.22)) { drag = CGSize(width: dir * 700, height: drag.height + 40) }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.22) {
            if dir < 0 {
                model.reject(card)
                drag = .zero
            } else {
                let url = model.accept(card)
                openRecipe(url)
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { drag = .zero }
            }
            flying = false
        }
    }

    private func open(_ card: DeckCard) {
        guard !flying, drag == .zero else { return }
        openRecipe(Config.url(card.href))
    }

    // MARK: кнопки ✕ · ← · + (круглі, 48 pt, на розмитому низі картки)

    private var buttons: some View {
        HStack(spacing: 57) {
            round("xmark", label: "Не моє — поки не показувати") {
                if let c = model.cards.first { fly(c, dir: -1) }
            }
            round("arrow.left", label: "Назад — повернути попередню") {
                decisions += 1
                withAnimation(.spring(response: 0.4, dampingFraction: 0.8)) { model.undo() }
            }
            .disabled(!model.canUndo)
            .opacity(model.canUndo ? 1 : 0.45)
            round("plus", label: "Готую — відкрити рецепт") {
                if let c = model.cards.first { fly(c, dir: 1) }
            }
        }
    }

    private func round(_ symbol: String, label: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol)
                .font(.system(size: 19, weight: .medium))
                .foregroundStyle(Theme.onPhoto)
                .frame(width: 48, height: 48)
                .background(Circle().fill(Color.white.opacity(0.14)))
                .overlay(Circle().strokeBorder(Color.white.opacity(0.22), lineWidth: 1))
                .contentShape(Circle().inset(by: -6))
        }
        .buttonStyle(PressStyle())
        .accessibilityLabel(label)
    }

    private func message(_ text: String, action: String?, run: @escaping () -> Void) -> some View {
        VStack(spacing: 16) {
            Text(text).font(.title3).multilineTextAlignment(.center)
            if let action {
                Button(action, action: run).buttonStyle(.borderedProminent).tint(.primary)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

/// Натиск: кнопка трохи меншає (як системні).
struct PressStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .scaleEffect(configuration.isPressed ? 0.92 : 1)
            .animation(.spring(response: 0.25, dampingFraction: 0.7), value: configuration.isPressed)
    }
}
