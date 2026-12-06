import SwiftUI

struct WeekDay: Decodable, Identifiable {
    let i: Int
    let label: String
    let full: String
    let id: String
    let title: String
    let emoji: String
    let minutes: Int
    let photo: String?
}

struct CartLine: Decodable, Identifiable {
    let key: String
    let name: String
    let cost: Double
    let costText: String
    let regularText: String?
    let promo: Bool
    let emoji: String
    var id: String { key }
}

struct Aisle: Decodable, Identifiable {
    let title: String
    let lines: [CartLine]
    var id: String { title }
}

struct KeyName: Decodable, Identifiable {
    let key: String
    let name: String
    var id: String { key }
}

struct WeekResponse: Decodable {
    let guest: Bool
    let csrf: String
    let people: Int
    let demo: Bool
    let store: String?
    let canOrder: Bool
    let key: String
    let total: Double
    let totalText: String
    let saving: Double
    let savingText: String?
    let days: [WeekDay]
    let aisles: [Aisle]
    let extras: [String]
    let pantry: [KeyName]
    let home: [KeyName]
    var checks: ListChecks? = nil
    var family: Bool? = nil
}

/// Галочки списку на сервері (увійшли): спільні для сім'ї й усіх пристроїв.
struct ListChecks: Decodable {
    let key: String
    let skip: [String]
    let cleared: Bool
}

struct Peek: Decodable {
    let n: Int?
    let sample: [String]?
}

struct OrderResult: Decodable, Identifiable {
    let ok: Bool
    let count: Int?
    let productsTotal: Double?
    let total: Double?
    let missing: [String]?
    let checkout: String?
    let checkoutMobile: String?
    var id: Int { count ?? 0 }
}

/// Меню тижня і «Що купити»: дані з GET /api/v1/week; «Інша страва», «закінчилось», замовлення — ті самі POST, що й на сайті.
@Observable
@MainActor
final class WeekModel {
    var data: WeekResponse?
    var error: String?
    var busyDay: Int?
    /// Зняті галочки («вже є вдома») — пам'ятаємо для цього меню, як сайт (localStorage з тим самим ключем).
    var skip: Set<String> = []
    // замовлення в «Сільпо»
    var ordering = false
    var askOld: Peek?
    var result: OrderResult?
    var orderError: String?

    func load() async {
        do {
            let d: WeekResponse = try await API.get("/api/v1/week", query: [])
            data = d
            skip = d.checks.map { Set($0.skip) } ?? Set(UserDefaults.standard.stringArray(forKey: d.key) ?? [])
            error = nil
        } catch {
            if data == nil { self.error = "Не вдалося завантажити меню. Перевірте інтернет." }
        }
    }

    func swap(_ day: WeekDay) {
        guard let d = data, busyDay == nil else { return }
        busyDay = day.i
        Task {
            await API.post("/menu/swap", ["csrf": d.csrf, "i": String(day.i)])
            await load()
            busyDay = nil
        }
    }

    private var pending = 0

    func toggle(_ key: String) {
        let on = skip.contains(key)            // було знято → знову купуємо
        if on { skip.remove(key) } else { skip.insert(key) }
        guard let d = data else { return }
        UserDefaults.standard.set(Array(skip), forKey: d.key)
        guard !d.guest else { return }
        pending += 1
        Task {
            await API.post("/list/check", ["csrf": d.csrf, "key": d.key, "items": key, "on": on ? "1" : "0"])
            pending -= 1
        }
    }

    /// Що відмітили інші в сім'ї (чи на іншому пристрої) — підтягуємо, поки відкритий список.
    func refreshChecks() async {
        guard let d = data, !d.guest, pending == 0 else { return }
        guard let c: ListChecks = try? await API.get("/api/v1/list", query: [URLQueryItem(name: "key", value: d.key)]),
              pending == 0, c.key == data?.key else { return }
        let nx = Set(c.skip)
        if nx != skip { skip = nx }
    }

    var total: Double {
        (data?.aisles ?? []).flatMap(\.lines).filter { !skip.contains($0.key) }.reduce(0) { $0 + $1.cost }
    }

    var count: Int {
        guard let d = data else { return 0 }
        return d.aisles.flatMap(\.lines).filter { !skip.contains($0.key) }.count + d.extras.filter { !skip.contains("x:" + $0) }.count
    }

    func needAgain(_ k: KeyName, home: Bool) {
        guard let d = data else { return }
        Task {
            if home { await API.post("/menu/have", ["csrf": d.csrf, "key": k.key, "op": "remove"]) }
            else { await API.post("/menu/pantry", ["csrf": d.csrf, "key": k.key]) }
            await load()
        }
    }

    /// «Замовити в «Сільпо»» (варіант А): кошик «Сільпо» порожній — кладемо одразу; ні — питаємо, прибрати старе чи додати.
    func order() {
        guard !ordering else { return }
        orderError = nil
        ordering = true
        Task {
            let peek: Peek? = try? await API.get("/silpo/cart/peek", query: [])
            if let n = peek?.n, n > 0 {
                askOld = peek
                ordering = false
            } else {
                await place(mode: "add")
            }
        }
    }

    func place(mode: String) async {
        guard let d = data else { return }
        ordering = true
        askOld = nil
        do {
            result = try await API.postJSON("/menu/silpo-cart",
                                            ["csrf": d.csrf, "bought": skip.sorted().joined(separator: ","), "mode": mode, "json": "1"])
        } catch let m as APIMessage {
            orderError = m.error
        } catch {
            orderError = "«Сільпо» не відповіло. Спробуйте ще раз за хвилину."
        }
        ordering = false
    }
}

struct WeekView: View {
    var cart: Bool = false
    var open: (Route) -> Void
    @State private var model = WeekModel()
    @State private var pane = 0

    var body: some View {
        VStack(spacing: 12) {
            Picker("Розділ", selection: $pane) {
                Text("Меню").tag(0)
                Text("Що купити").tag(1)
            }
            .pickerStyle(.segmented)
            .padding(.horizontal, 16)
            if let d = model.data {
                if pane == 0 { menuList(d) } else { cartList(d) }
            } else if let err = model.error {
                Spacer()
                Text(err).multilineTextAlignment(.center).padding()
                Button("Спробувати ще") { Task { await model.load() } }.buttonStyle(.borderedProminent).tint(.primary)
                Spacer()
            } else {
                Spacer(); ProgressView(); Spacer()
            }
        }
        .background(Theme.bg.ignoresSafeArea())
        .onChange(of: model.count) { _, n in if model.data != nil { CartBadge.shared.setList(n) } }   // число на кошику-персонажі
        .navigationTitle("Тиждень")
        .navigationBarTitleDisplayMode(.inline)
        .task {
            if cart { pane = 1 }
            if model.data == nil { await model.load() }
        }
        .sheet(item: Binding(get: { model.askOld.map { PeekBox(peek: $0) } }, set: { if $0 == nil { model.askOld = nil } })) { box in
            OldCartSheet(peek: box.peek) { mode in Task { await model.place(mode: mode) } }
                .presentationDetents([.medium])
                .presentationCornerRadius(28)
        }
        .sheet(item: $model.result) { r in
            OrderDoneSheet(result: r)
                .presentationDetents([.medium])
                .presentationCornerRadius(28)
        }
    }

    // MARK: меню по днях

    private func menuList(_ d: WeekResponse) -> some View {
        List {
            ForEach(d.days) { day in
                HStack(spacing: 14) {
                    Remote(url: day.photo, emoji: day.emoji)
                        .frame(width: 66, height: 88)
                        .clipShape(RoundedRectangle(cornerRadius: 18, style: .continuous))
                    VStack(alignment: .leading, spacing: 3) {
                        Text(day.full.isEmpty ? day.label : day.full).font(.footnote).foregroundStyle(.secondary)
                        Text(day.title).font(.body).lineLimit(2)
                        Text("\(day.minutes) хв").font(.footnote).foregroundStyle(.secondary)
                    }
                    Spacer(minLength: 4)
                    if model.busyDay == day.i {
                        ProgressView().frame(width: 44, height: 44)
                    } else {
                        Button { model.swap(day) } label: {
                            Image(systemName: "arrow.triangle.2.circlepath").frame(width: 44, height: 44)
                        }
                        .buttonStyle(.borderless)
                        .accessibilityLabel("Інша страва на \(day.full)")
                    }
                }
                .contentShape(Rectangle())
                .onTapGesture { open(.recipe(id: day.id, people: d.people, buy: nil)) }
                .listRowBackground(Color(.secondarySystemGroupedBackground))
            }
        }
        .scrollContentBackground(.hidden)
        .refreshable { await model.load() }
        .sensoryFeedback(.success, trigger: d.days.map(\.id))
    }

    // MARK: що купити

    private func cartList(_ d: WeekResponse) -> some View {
        List {
            Section {
                HStack(alignment: .firstTextBaseline) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("≈ \(Int(model.total.rounded())) ₴").font(.system(size: 30, weight: .light)).monospacedDigit()
                        Text("\(model.count) \(plural(model.count, "продукт", "продукти", "продуктів"))").font(.footnote).foregroundStyle(.secondary)
                    }
                    Spacer()
                    VStack(alignment: .trailing, spacing: 2) {
                        if let s = d.savingText { Text("−\(s)").font(.headline).foregroundStyle(.orange) }
                        Text(d.demo ? "демо-ціни" : (d.store.map { "«Сільпо» · \($0)" } ?? "")).font(.caption).foregroundStyle(.secondary)
                    }
                }
                if d.family == true {
                    Label("Спільний кошик сім'ї: галочки бачать усі", systemImage: "person.2").font(.footnote).foregroundStyle(.secondary)
                } else {
                    Text("Зніміть галочку з того, що вже є вдома").font(.footnote).foregroundStyle(.secondary)
                }
            }
            ForEach(d.aisles) { aisle in
                Section(aisle.title) {
                    ForEach(aisle.lines) { l in checkRow(key: l.key, title: "\(l.emoji) \(l.name)", price: l.costText, old: l.regularText) }
                }
            }
            if !d.extras.isEmpty {
                Section("Для ваших страв") {
                    ForEach(d.extras, id: \.self) { x in checkRow(key: "x:" + x, title: x, price: nil, old: nil) }
                }
            }
            if !d.pantry.isEmpty || !d.home.isEmpty {
                Section("Не купуємо") {
                    ForEach(d.pantry) { k in offRow(k, note: "мабуть, є", home: false) }
                    ForEach(d.home) { k in offRow(k, note: "є вдома", home: true) }
                }
            }
            if let e = model.orderError {
                Text(e).foregroundStyle(.orange)
            }
        }
        .scrollContentBackground(.hidden)
        .refreshable { await model.load() }
        .safeAreaInset(edge: .bottom) { orderButton(d) }
        .task(id: d.key) {                     // живі галочки: кожні 4 с, поки список на екрані
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(4))
                await model.refreshChecks()
            }
        }
    }

    private func checkRow(key: String, title: String, price: String?, old: String?) -> some View {
        let on = !model.skip.contains(key)
        return Button { model.toggle(key) } label: {
            HStack(spacing: 12) {
                Image(systemName: on ? "checkmark.circle.fill" : "circle")
                    .font(.title3)
                    .foregroundStyle(on ? Color.primary : Color.secondary)
                Text(title).foregroundStyle(on ? Color.primary : Color.secondary).strikethrough(!on)
                Spacer()
                if let old { Text(old).strikethrough().font(.footnote).foregroundStyle(.secondary) }
                if let price { Text(price).foregroundStyle(old != nil ? Color.orange : Color.primary).monospacedDigit() }
            }
            .frame(minHeight: 40)
        }
        .buttonStyle(.plain)
        .sensoryFeedback(.selection, trigger: on)
        .listRowBackground(Color(.secondarySystemGroupedBackground))
    }

    private func offRow(_ k: KeyName, note: String, home: Bool) -> some View {
        Button { model.needAgain(k, home: home) } label: {
            HStack {
                Image(systemName: "circle").foregroundStyle(.secondary)
                Text(k.name).foregroundStyle(.secondary)
                Spacer()
                Text(note).font(.footnote).foregroundStyle(.secondary)
            }
        }
        .buttonStyle(.plain)
        .accessibilityLabel("\(k.name): \(note). Торкніться, якщо закінчилось — додамо в покупки")
        .listRowBackground(Color(.secondarySystemGroupedBackground))
    }

    private func orderButton(_ d: WeekResponse) -> some View {
        Button {
            if d.guest { open(.register) }
            else if !d.canOrder { open(.silpo) }
            else { model.order() }
        } label: {
            Group {
                if model.ordering { ProgressView().tint(.white) }
                else { Text(d.guest ? "Увійти й замовити" : "Замовити в «Сільпо»").font(.headline) }
            }
            .frame(maxWidth: .infinity, minHeight: 56)
        }
        .buttonStyle(CapsuleStyle())
        .disabled(model.ordering || model.count == 0)
        .padding(.horizontal, 16)
        .padding(.bottom, 8)
    }
}

private struct PeekBox: Identifiable {
    let peek: Peek
    var id: Int { peek.n ?? 0 }
}

/// Шторка варіанту А: у «Сільпо» вже є товари — прибрати й покласти лише список чи додати.
struct OldCartSheet: View {
    let peek: Peek
    var choose: (String) -> Void

    var body: some View {
        let n = peek.n ?? 0
        let sample = peek.sample ?? []
        VStack(alignment: .leading, spacing: 14) {
            Text("У «Сільпо» вже є \(n) \(plural(n, "товар", "товари", "товарів"))").font(.title3.weight(.semibold)).padding(.top, 24)
            FlowLayout(spacing: 8) {
                ForEach(sample, id: \.self) { s in
                    Text(s).padding(.horizontal, 14).padding(.vertical, 8).background(Capsule().fill(Color(.secondarySystemGroupedBackground)))
                }
                if n > sample.count {
                    Text("та ще \(n - sample.count)").foregroundStyle(.secondary).padding(.horizontal, 14).padding(.vertical, 8)
                        .background(Capsule().fill(Color(.secondarySystemGroupedBackground)))
                }
            }
            Text("Залишилось з минулого разу. Що з ними зробити?").foregroundStyle(.secondary)
            Button { choose("replace") } label: {
                Text("Прибрати й покласти лише список").font(.headline).frame(maxWidth: .infinity, minHeight: 54)
            }
            .buttonStyle(CapsuleStyle())
            Button { choose("add") } label: {
                Text("Залишити й додати список").font(.headline).frame(maxWidth: .infinity, minHeight: 54)
                    .background(Capsule().fill(Color.primary.opacity(0.08)))
            }
            .buttonStyle(.plain)
            Text("Прибране з кошика «Сільпо» не повернеться").font(.footnote).foregroundStyle(.secondary).frame(maxWidth: .infinity)
        }
        .padding(.horizontal, 16)
    }
}

/// Готово: скільки в кошику «Сільпо», чого немає — і одна дія: оплатити в «Сільпо» (застосунок, якщо є, інакше сайт).
struct OrderDoneSheet: View {
    let result: OrderResult

    var body: some View {
        VStack(spacing: 16) {
            Image(systemName: "checkmark").font(.title.weight(.semibold)).foregroundStyle(Color(.systemBackground))
                .frame(width: 56, height: 56).background(Circle().fill(Color.primary)).padding(.top, 28)
            Text("У кошику «Сільпо» — \(result.count ?? 0) \(plural(result.count ?? 0, "товар", "товари", "товарів"))")
                .font(.title3.weight(.semibold)).multilineTextAlignment(.center)
            if let t = result.productsTotal ?? result.total, t > 0 { Text("\(Int(t.rounded())) ₴").foregroundStyle(.secondary) }
            if let m = result.missing, !m.isEmpty {
                Text("Немає в наявності: \(m.joined(separator: ", "))").font(.footnote).foregroundStyle(.orange).multilineTextAlignment(.center)
            }
            Button {
                let app = result.checkoutMobile.flatMap(URL.init(string:))
                let web = result.checkout.flatMap(URL.init(string:)) ?? URL(string: "https://silpo.ua/cart")!
                if let app {
                    UIApplication.shared.open(app, options: [:]) { ok in if !ok { UIApplication.shared.open(web) } }
                } else {
                    UIApplication.shared.open(web)
                }
            } label: {
                Text("Оплатити в «Сільпо»").font(.headline).frame(maxWidth: .infinity, minHeight: 54)
            }
            .buttonStyle(CapsuleStyle())
            Spacer()
        }
        .padding(.horizontal, 16)
    }
}
