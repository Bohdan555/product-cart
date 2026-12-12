import SwiftUI

/// Рецепт: дані з GET /api/v1/recipe/{id}; закладка, зірки, «Приготовано» — ті самі POST, що й на сайті.
@Observable
@MainActor
final class RecipeModel {
    let id: String
    var recipe: RecipeDetail?
    var people: Int?
    var error: String?

    init(id: String, people: Int? = nil) {
        self.id = id
        self.people = people
    }

    func load() async {
        do {
            let r = try await API.recipe(id, people: people)
            recipe = r
            people = r.people
            error = nil
        } catch {
            self.error = "Не вдалося відкрити рецепт. Перевірте інтернет."
        }
    }

    func changePeople(_ delta: Int) {
        guard let p = people else { return }
        let next = max(1, min(12, p + delta))
        guard next != p else { return }
        people = next
        Task { await load() }
    }

    func toggleLike() {
        guard var r = recipe else { return }
        r.liked.toggle()
        recipe = r
        Task { await API.post("/menu/like", ["csrf": r.csrf, "id": r.id]) }
    }

    func rate(_ stars: Int) {
        guard var r = recipe, let old = r.rating else { return }
        let sum = old.avg * Double(old.count) - Double(old.mine) + Double(stars)
        let count = old.count + (old.mine == 0 ? 1 : 0)
        r.rating = RecipeRating(avg: count > 0 ? (sum / Double(count) * 10).rounded() / 10 : 0, count: count, mine: stars)
        recipe = r
        Task { await API.post("/recipe/rate", ["csrf": r.csrf, "id": r.id, "stars": String(stars)]) }
    }
}

struct RecipeView: View {
    @State private var model: RecipeModel
    /// адреса сайту для «Купити в «Сільпо»» (сторінка страви з колоди), поки кошик не переписано
    var buyURL: URL?
    var openWeb: (URL) -> Void = { _ in }

    @State private var tab = 0
    @State private var cooking = false
    @State private var rating = false

    init(id: String, people: Int? = nil, buyURL: URL? = nil, openWeb: @escaping (URL) -> Void = { _ in }) {
        _model = State(initialValue: RecipeModel(id: id, people: people))
        self.buyURL = buyURL
        self.openWeb = openWeb
    }

    var body: some View {
        Group {
            if let r = model.recipe {
                content(r)
            } else if let err = model.error {
                VStack(spacing: 16) {
                    Text(err).multilineTextAlignment(.center)
                    Button("Спробувати ще") { Task { await model.load() } }.buttonStyle(.borderedProminent).tint(.primary)
                }
                .padding()
            } else {
                ProgressView()
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Theme.bg.ignoresSafeArea())
        .navigationBarTitleDisplayMode(.inline)
        .toolbar { toolbar }
        .task {
            if model.recipe == nil { await model.load() }
            if UserDefaults.standard.bool(forKey: "cook"), model.recipe?.steps.isEmpty == false { cooking = true }   // для знімків: `-cook YES`
        }
        .fullScreenCover(isPresented: $cooking) {
            if let r = model.recipe {
                CookMode(recipe: r) { finished in
                    cooking = false
                    if finished, r.rating != nil { rating = true }
                }
            }
        }
        .sheet(isPresented: $rating) {
            RateSheet(current: model.recipe?.rating?.mine ?? 0) { stars in
                model.rate(stars)
                rating = false
            }
            .presentationDetents([.height(300)])
            .presentationCornerRadius(28)
        }
    }

    @ToolbarContentBuilder
    private var toolbar: some ToolbarContent {
        ToolbarItemGroup(placement: .topBarTrailing) {
            if let r = model.recipe {
                if let s = r.shareUrl, let u = URL(string: s) {
                    ShareLink(item: u, subject: Text(r.title), message: Text("\(r.title) — \(r.minutes) хв. Рецепт з «Кошика»")) {
                        Image(systemName: "square.and.arrow.up")
                    }
                    .accessibilityLabel("Поділитися рецептом")
                }
                Button { model.toggleLike() } label: {
                    Image(systemName: r.liked ? "bookmark.fill" : "bookmark")
                }
                .sensoryFeedback(.selection, trigger: r.liked)
                .accessibilityLabel(r.liked ? "Прибрати з улюблених" : "Зберегти в улюблені")
            }
        }
    }

    private func content(_ r: RecipeDetail) -> some View {
        ScrollView {
            VStack(spacing: 14) {
                Text(r.title)
                    .font(.system(size: 28, weight: .regular))
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, 8)
                meta(r)
                HStack(spacing: 8) {     // порції й оцінка — дві капсули поруч, кнопки по 44 pt
                    portionsStepper(r)
                    if let rt = r.rating {
                        Button { rating = true } label: { ratingLine(rt) }
                            .buttonStyle(.plain)
                    }
                }
                Remote(url: r.photo, emoji: r.emoji)
                    .frame(width: 180, height: 240)
                    .clipShape(RoundedRectangle(cornerRadius: 47, style: .continuous))
                    .padding(.vertical, 6)
                if !r.steps.isEmpty {
                    Picker("Розділ", selection: $tab) {
                        Text("Продукти").tag(0)
                        Text("Рецепт").tag(1)
                    }
                    .pickerStyle(.segmented)
                }
                if tab == 0 || r.steps.isEmpty { ingredients(r) } else { steps(r) }
                if let src = r.src, let u = URL(string: src), let host = u.host {
                    Link("Рецепт з \(host)", destination: u).font(.footnote).foregroundStyle(.secondary)
                }
                Color.clear.frame(height: 90)
            }
            .padding(.horizontal, 16)
            .padding(.top, 8)
        }
        .safeAreaInset(edge: .bottom) { actions(r) }
    }

    private func meta(_ r: RecipeDetail) -> some View {
        HStack(spacing: 8) {
            Text("\(r.minutes) хв")
            if let k = r.kcal { Text("·"); Text("\(k) ккал") }
        }
        .font(.subheadline)
        .foregroundStyle(.secondary)
    }

    private func portionsStepper(_ r: RecipeDetail) -> some View {
        let n = model.people ?? r.people
        return HStack(spacing: 0) {
            Button { model.changePeople(-1) } label: {
                Image(systemName: "minus").frame(width: 44, height: 44).contentShape(Rectangle())
            }
            .disabled(n <= 1)
            .accessibilityLabel("Менше порцій")
            Text(portions(n)).monospacedDigit().frame(minWidth: 72)
            Button { model.changePeople(1) } label: {
                Image(systemName: "plus").frame(width: 44, height: 44).contentShape(Rectangle())
            }
            .disabled(n >= 12)
            .accessibilityLabel("Більше порцій")
        }
        .buttonStyle(.plain)
        .font(.subheadline.weight(.medium))
        .sensoryFeedback(.selection, trigger: n)
        .background(Capsule().fill(Color(.secondarySystemGroupedBackground)))
    }

    private func ratingLine(_ rt: RecipeRating) -> some View {
        HStack(spacing: 6) {
            Image(systemName: rt.count > 0 ? "star.fill" : "star").foregroundStyle(rt.count > 0 ? .orange : .secondary)
            if rt.count > 0 {
                Text(String(format: "%.1f", rt.avg).replacingOccurrences(of: ".", with: ",")).bold()
                Text("· \(rt.count) \(plural(rt.count, "оцінка", "оцінки", "оцінок"))").foregroundStyle(.secondary)
                if rt.mine > 0 { Text("Ваша \(rt.mine)★").foregroundStyle(.secondary) }
            } else {
                Text(rt.mine > 0 ? "Ваша \(rt.mine)★" : "Оцінити").fontWeight(.semibold)
            }
        }
        .font(.subheadline)
        .padding(.horizontal, 16).frame(height: 44)
        .background(Capsule().fill(Color(.secondarySystemGroupedBackground)))
    }

    private func ingredients(_ r: RecipeDetail) -> some View {
        VStack(spacing: 20) {
            VStack(spacing: 0) {
                ForEach(r.ingredients, id: \.key) { i in
                    row(i.name, i.qty)
                }
                ForEach(r.extras, id: \.self) { x in
                    row(x, "за смаком")
                }
            }
            .background(RoundedRectangle(cornerRadius: 20, style: .continuous).fill(Color(.secondarySystemGroupedBackground)))
            if let n = r.nutrition { kbju(n, share: r.normShare) }
        }
    }

    /// КБЖУ на 1 порцію — чотири числа в один рядок.
    private func kbju(_ n: Nutrition, share: Int?) -> some View {
        VStack(spacing: 10) {
            HStack(spacing: 4) {
                Text("На 1 порцію")
                if let share { Text("· \(share)% вашої денної норми").fontWeight(.semibold).foregroundStyle(.primary) }
            }
            .font(.footnote).foregroundStyle(.secondary)
            HStack(spacing: 4) {
                cell("\(n.kcal)", "ккал"); cell("\(n.p)", "білки, г"); cell("\(n.f)", "жири, г"); cell("\(n.c)", "вуглеводи, г")
            }
        }
        .padding(.vertical, 14).padding(.horizontal, 12)
        .frame(maxWidth: .infinity)
        .background(RoundedRectangle(cornerRadius: 20, style: .continuous).fill(Color(.secondarySystemGroupedBackground)))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("На одну порцію\(share.map { " (\($0)% вашої денної норми)" } ?? ""): \(n.kcal) ккал, білки \(n.p) г, жири \(n.f) г, вуглеводи \(n.c) г")
    }

    private func cell(_ v: String, _ t: String) -> some View {
        VStack(spacing: 2) {
            Text(v).font(.system(size: 22, weight: .light)).monospacedDigit()
            Text(t).font(.caption).foregroundStyle(.secondary).lineLimit(1).minimumScaleFactor(0.8)
        }
        .frame(maxWidth: .infinity)
    }

    private func row(_ name: String, _ qty: String) -> some View {
        HStack {
            Text(name)
            Spacer()
            Text(qty).foregroundStyle(.secondary).monospacedDigit()
        }
        .font(.body)
        .padding(.horizontal, 16)
        .frame(minHeight: 52)
        .overlay(alignment: .bottom) { Divider().padding(.leading, 16) }
    }

    private func steps(_ r: RecipeDetail) -> some View {
        VStack(alignment: .leading, spacing: 18) {
            ForEach(Array(r.steps.enumerated()), id: \.offset) { i, s in
                HStack(alignment: .firstTextBaseline, spacing: 14) {
                    Text(String(format: "%02d", i + 1)).font(.headline).foregroundStyle(.secondary).monospacedDigit()
                    Text(s).font(.body)
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.vertical, 6)
    }

    private func actions(_ r: RecipeDetail) -> some View {
        VStack(spacing: 8) {
            if !r.steps.isEmpty {
                Button { cooking = true } label: {
                    Text("Готувати").font(.headline).frame(maxWidth: .infinity, minHeight: 54)
                }
                .buttonStyle(CapsuleStyle())
            }
            if let buy = buyURL {
                Button("Купити продукти в «Сільпо»") { openWeb(buy) }
                    .font(.subheadline.weight(.semibold))
                    .frame(minHeight: 44)
            }
        }
        .padding(.horizontal, 16)
        .padding(.bottom, 8)
        .background(Theme.bg.opacity(0.94).ignoresSafeArea())
    }
}

/// Головна дія: чорна капсула вдень, світла — вночі («Кошик 2026»).
struct CapsuleStyle: ButtonStyle {
    @Environment(\.colorScheme) private var scheme
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .foregroundStyle(scheme == .dark ? Color(red: 0.07, green: 0.07, blue: 0.07) : .white)
            .background(Capsule().fill(scheme == .dark ? Color(red: 0.95, green: 0.94, blue: 0.93) : Color(red: 0.12, green: 0.12, blue: 0.12)))
            .scaleEffect(configuration.isPressed ? 0.97 : 1)
            .animation(.spring(response: 0.25, dampingFraction: 0.7), value: configuration.isPressed)
    }
}

/// Покроковий режим: крок на весь екран, великий текст, свайп або кнопки, екран не гасне.
struct CookMode: View {
    let recipe: RecipeDetail
    var done: (Bool) -> Void
    @State private var step = 0
    @State private var timers = Timers.shared

    /// «Таймер · 20 хв» під кроком, де є час; запущений — показує відлік (він же в Dynamic Island).
    @ViewBuilder
    private func timerButton(step i: Int, text: String, minutes m: Int) -> some View {
        if let t = timers.timer(forStep: i, dish: recipe.title) {
            let now = Date()
            HStack(spacing: 10) {
                Image(systemName: "timer")
                Text(timerInterval: now...max(now, t.ends), countsDown: true).monospacedDigit()
                Spacer()
                Button("Зупинити") { timers.cancel(t) }.font(.subheadline)
            }
            .font(.title3.weight(.semibold))
            .padding(.horizontal, 18).frame(minHeight: 54)
            .background(Capsule().fill(Color.orange.opacity(0.15)))
        } else {
            Button {
                let short = text.split(separator: " ").prefix(4).joined(separator: " ")
                timers.start(dish: recipe.title, emoji: recipe.emoji, label: "Крок \(i + 1) · \(short)", step: i, minutes: m)
            } label: {
                Label(m >= 60 && m % 60 == 0 ? "Таймер · \(m / 60) год" : "Таймер · \(m) хв", systemImage: "timer")
                    .font(.headline).padding(.horizontal, 20).frame(minHeight: 54)
                    .background(Capsule().strokeBorder(Color.orange, lineWidth: 2))
            }
            .buttonStyle(PressStyle())
            .sensoryFeedback(.start, trigger: timers.running.count)
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Button { done(false) } label: { Image(systemName: "xmark").font(.headline).frame(width: 44, height: 44) }
                    .accessibilityLabel("Закрити")
                Spacer()
                Text("Крок \(step + 1) з \(recipe.steps.count)").font(.subheadline).foregroundStyle(.secondary).monospacedDigit()
                Spacer()
                Color.clear.frame(width: 44, height: 44)
            }
            .padding(.horizontal, 8)
            ProgressView(value: Double(step + 1), total: Double(max(1, recipe.steps.count)))
                .tint(.orange)
                .padding(.horizontal, 20)
            TimersBar().padding(.top, 10)
            TabView(selection: $step) {
                ForEach(Array(recipe.steps.enumerated()), id: \.offset) { i, s in
                    ScrollView {
                        VStack(alignment: .leading, spacing: 20) {
                            Text(s)
                                .font(.system(size: 28, weight: .regular))
                                .frame(maxWidth: .infinity, alignment: .leading)
                            if let m = stepMinutes(s) { timerButton(step: i, text: s, minutes: m) }
                        }
                        .padding(24)
                    }
                    .tag(i)
                }
            }
            .tabViewStyle(.page(indexDisplayMode: .never))
            .sensoryFeedback(.selection, trigger: step)
            HStack(spacing: 12) {
                Button("Назад") { withAnimation { step = max(0, step - 1) } }
                    .frame(maxWidth: .infinity, minHeight: 54)
                    .background(Capsule().fill(Color.primary.opacity(0.08)))
                    .disabled(step == 0)
                Button {
                    if step + 1 >= recipe.steps.count { done(true) } else { withAnimation { step += 1 } }
                } label: {
                    Text(step + 1 >= recipe.steps.count ? "Готово" : "Далі").font(.headline).frame(maxWidth: .infinity, minHeight: 54)
                }
                .buttonStyle(CapsuleStyle())
            }
            .padding(.horizontal, 16)
            .padding(.bottom, 12)
        }
        .background(Theme.bg.ignoresSafeArea())
        .sensoryFeedback(.warning, trigger: timers.finished)
        .onAppear { UIApplication.shared.isIdleTimerDisabled = true }
        .onDisappear { UIApplication.shared.isIdleTimerDisabled = false }
    }
}

/// «Як вийшло?» — провести пальцем по зірках; відпустили — збережено.
struct RateSheet: View {
    let current: Int
    var save: (Int) -> Void
    @State private var stars = 0
    private let words = ["", "Не вийшло", "Так собі", "Нормально", "Смачно", "Дуже смачно"]

    var body: some View {
        VStack(spacing: 18) {
            Text("Як вийшло?").font(.title2.weight(.semibold)).padding(.top, 24)
            GeometryReader { g in
                HStack(spacing: 0) {
                    ForEach(1...5, id: \.self) { i in
                        Image(systemName: i <= stars ? "star.fill" : "star")
                            .font(.system(size: 38))
                            .foregroundStyle(i <= stars ? Color.orange : Color.secondary)
                            .frame(maxWidth: .infinity)
                    }
                }
                .frame(height: 56)
                .contentShape(Rectangle())
                .gesture(DragGesture(minimumDistance: 0)
                    .onChanged { v in stars = max(1, min(5, Int(v.location.x / (g.size.width / 5)) + 1)) }
                    .onEnded { _ in save(stars) })
            }
            .frame(height: 56)
            .padding(.horizontal, 24)
            .sensoryFeedback(.selection, trigger: stars)
            Text(words[stars]).font(.headline).foregroundStyle(.secondary).frame(height: 24)
            Spacer()
        }
        .onAppear { stars = current }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Оцінка: \(stars) з 5")
        .accessibilityAdjustableAction { dir in
            switch dir {
            case .increment: stars = min(5, stars + 1)
            case .decrement: stars = max(1, stars - 1)
            @unknown default: break
            }
        }
    }
}

func plural(_ n: Int, _ one: String, _ few: String, _ many: String) -> String {
    let m10 = n % 10, m100 = n % 100
    if m10 == 1 && m100 != 11 { return one }
    if (2...4).contains(m10) && !(12...14).contains(m100) { return few }
    return many
}

func portions(_ n: Int) -> String { "\(n) \(plural(n, "порція", "порції", "порцій"))" }
