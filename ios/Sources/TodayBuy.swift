import SwiftUI

struct BuyLine: Decodable, Identifiable {
    let key: String
    let name: String
    let cost: Double
    let costText: String
    let regularText: String?
    let promo: Bool
    let emoji: String
    let assumed: Bool
    var id: String { key }
}

struct TodayBuyResponse: Decodable {
    let id: String
    let title: String
    let people: Int
    let guest: Bool
    let csrf: String
    let demo: Bool
    let canOrder: Bool
    let store: String?
    let have: [String]
    let need: [String]
    let lines: [BuyLine]
    let total: Double
    let totalText: String
    let savingText: String?
    let home: [KeyName]
    let assumed: [KeyName]
}

/// Докупити бракуюче для страви з колоди: GET /api/v1/today/dish/{id} (той самий розрахунок, що й сторінка страви);
/// замовлення — POST /today/cart з json=1 (варіант А: кошик «Сільпо» не порожній — питаємо, прибрати чи додати).
@Observable
@MainActor
final class TodayBuyModel {
    enum Step { case list, askOld(Peek), done(OrderResult) }

    let id: String
    /// параметри колоди: have, t, n, k (прилади); need — змінює людина («мабуть, є» → «немає»)
    private var query: [URLQueryItem]
    var data: TodayBuyResponse?
    var error: String?
    var orderError: String?
    var busy = false
    var step: Step = .list

    init(id: String, url: URL, people: Int?) {
        self.id = id
        query = (URLComponents(url: url, resolvingAgainstBaseURL: true)?.queryItems ?? []).filter { $0.name != "native" && $0.name != "meal" }
        if let people {         // порції змінили на екрані рецепта — рахуємо на стільки ж
            query.removeAll { $0.name == "n" }
            query.append(URLQueryItem(name: "n", value: String(people)))
        }
    }

    private var need: [String] {
        query.first(where: { $0.name == "need" })?.value?.split(separator: ",").map(String.init).filter { !$0.isEmpty } ?? []
    }

    func load() async {
        do {
            data = try await API.get("/api/v1/today/dish/\(id)", query: query)
            error = nil
        } catch {
            if data == nil { self.error = "Не вдалося порахувати покупки. Перевірте інтернет." }
        }
    }

    /// «мабуть, є» → «немає» (докупити) і назад.
    func toggleNeed(_ key: String) {
        var n = need
        if let i = n.firstIndex(of: key) { n.remove(at: i) } else { n.append(key) }
        query.removeAll { $0.name == "need" }
        if !n.isEmpty { query.append(URLQueryItem(name: "need", value: n.joined(separator: ","))) }
        Task { await load() }
    }

    func order() {
        guard !busy else { return }
        orderError = nil
        busy = true
        Task {
            let peek: Peek? = try? await API.get("/silpo/cart/peek", query: [])
            if let n = peek?.n, n > 0 {
                step = .askOld(peek!)
                busy = false
            } else {
                await place(mode: "add")
            }
        }
    }

    func place(mode: String) async {
        guard let d = data else { return }
        busy = true
        step = .list
        var form = ["csrf": d.csrf, "id": d.id, "n": String(d.people), "have": d.have.joined(separator: ","),
                    "need": d.need.joined(separator: ","), "mode": mode, "json": "1"]
        if let k = query.first(where: { $0.name == "k" })?.value { form["k"] = k }
        do {
            let r: OrderResult = try await API.postJSON("/today/cart", form)
            step = .done(r)
        } catch let m as APIMessage {
            orderError = m.error
        } catch {
            orderError = "«Сільпо» не відповіло. Спробуйте ще раз за хвилину."
        }
        busy = false
    }
}

struct TodayBuySheet: View {
    @State private var model: TodayBuyModel
    /// вхід чи підключення «Сільпо» — шторка закривається, екран відкривається в стеку рецепта
    var open: (Route) -> Void
    @Environment(\.dismiss) private var dismiss

    init(id: String, url: URL, people: Int?, open: @escaping (Route) -> Void) {
        _model = State(initialValue: TodayBuyModel(id: id, url: url, people: people))
        self.open = open
    }

    var body: some View {
        Group {
            switch model.step {
            case .askOld(let peek):
                OldCartSheet(peek: peek) { mode in Task { await model.place(mode: mode) } }
            case .done(let r):
                OrderDoneSheet(result: r)
            case .list:
                if let d = model.data {
                    list(d)
                } else if let e = model.error {
                    VStack(spacing: 16) {
                        Text(e).multilineTextAlignment(.center)
                        Button("Спробувати ще") { Task { await model.load() } }.buttonStyle(.borderedProminent).tint(.primary)
                    }
                    .padding()
                    .frame(maxHeight: .infinity)
                } else {
                    ProgressView().frame(maxHeight: .infinity)
                }
            }
        }
        .animation(.spring(response: 0.35, dampingFraction: 0.85), value: stepKey)
        .task { if model.data == nil { await model.load() } }
    }

    private var stepKey: Int {
        switch model.step {
        case .list: return 0
        case .askOld: return 1
        case .done: return 2
        }
    }

    private func list(_ d: TodayBuyResponse) -> some View {
        List {
            Section {
                VStack(alignment: .leading, spacing: 4) {
                    Text("Докупити для «\(d.title)»").font(.title3.weight(.semibold))
                    HStack(alignment: .firstTextBaseline) {
                        Text("≈ \(d.totalText)").font(.system(size: 30, weight: .light)).monospacedDigit()
                        Spacer()
                        if let s = d.savingText { Text("−\(s)").font(.headline).foregroundStyle(.orange) }
                    }
                    Text(caption(d)).font(.footnote).foregroundStyle(.secondary)
                }
                .padding(.vertical, 4)
            }
            if d.lines.isEmpty {
                Section { Text("Усе для страви вже є вдома — докуповувати нічого.").foregroundStyle(.secondary) }
            } else {
                Section("Купити") {
                    ForEach(d.lines) { l in
                        HStack(spacing: 12) {
                            Text("\(l.emoji) \(l.name)")
                            Spacer()
                            if l.assumed {
                                Button("є вдома") { model.toggleNeed(l.key) }
                                    .font(.footnote).buttonStyle(.borderless)
                                    .accessibilityLabel("\(l.name) насправді є вдома")
                            }
                            if let old = l.regularText { Text(old).strikethrough().font(.footnote).foregroundStyle(.secondary) }
                            Text(l.costText).foregroundStyle(l.promo ? Color.orange : Color.primary).monospacedDigit()
                        }
                        .frame(minHeight: 40)
                        .listRowBackground(Color(.secondarySystemGroupedBackground))
                    }
                }
            }
            if !d.assumed.isEmpty {
                Section("Мабуть, є вдома") {
                    ForEach(d.assumed) { k in
                        HStack {
                            Text(k.name).foregroundStyle(.secondary)
                            Spacer()
                            Button("немає") { model.toggleNeed(k.key) }
                                .font(.footnote).buttonStyle(.borderless)
                                .accessibilityLabel("\(k.name): немає, треба купити")
                        }
                        .frame(minHeight: 40)
                        .listRowBackground(Color(.secondarySystemGroupedBackground))
                    }
                }
            }
            if !d.home.isEmpty {
                Section("Є вдома") {
                    Text(d.home.map(\.name).joined(separator: ", ")).font(.footnote).foregroundStyle(.secondary)
                        .listRowBackground(Color(.secondarySystemGroupedBackground))
                }
            }
            if let e = model.orderError {
                Text(e).foregroundStyle(.orange)
            }
        }
        .scrollContentBackground(.hidden)
        .background(Theme.bg.ignoresSafeArea())
        .sensoryFeedback(.selection, trigger: d.need)
        .safeAreaInset(edge: .bottom) {
            if !d.lines.isEmpty { button(d) }
        }
    }

    private func caption(_ d: TodayBuyResponse) -> String {
        let who = "на \(d.people) \(plural(d.people, "людину", "людини", "людей"))"
        if d.demo { return "\(who) · орієнтовні ціни" }
        return d.store.map { "\(who) · «Сільпо», \($0)" } ?? who
    }

    private func button(_ d: TodayBuyResponse) -> some View {
        Button {
            if d.guest { dismiss(); open(.register) }
            else if !d.canOrder { dismiss(); open(.silpo) }
            else { model.order() }
        } label: {
            Group {
                if model.busy { ProgressView().tint(.white) }
                else if d.guest { Text("Увійти й замовити").font(.headline) }
                else if !d.canOrder { Text("Підключити «Сільпо»").font(.headline) }
                else { Text("Додати \(d.lines.count) в кошик · \(d.totalText)").font(.headline) }
            }
            .frame(maxWidth: .infinity, minHeight: 56)
        }
        .buttonStyle(CapsuleStyle())
        .disabled(model.busy)
        .padding(.horizontal, 16)
        .padding(.bottom, 8)
    }
}
