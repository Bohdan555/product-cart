import SwiftUI

struct WatchWord: Decodable, Hashable, Identifiable {
    var word: String
    var min: Int?
    var id: String { word }
}

struct NotifyInfo: Decodable {
    let guest: Bool
    let csrf: String?
    let tgOn: Bool?
    let linked: Bool?
    let startUrl: String?
    var tgDeals: Bool?
    var tgWeekly: Bool?
    var tgExpiry: Bool?
    let expiryOn: Bool?
    var watchDefault: Int?
    var watch: [WatchWord]?
    let phoneReady: Bool?
    var phoneOn: Bool?
}

/// Сповіщення: Telegram (акції, меню тижня, термін придатності) і слова для стеження за акціями.
/// Зберігається одразу — POST /notify з усіма полями, як форма на сайті. «На телефон» — нативні сповіщення (Push.swift).
@Observable
@MainActor
final class NotifyModel {
    var info: NotifyInfo?
    /// iPhone не дозволив сповіщення — підказуємо, де ввімкнути
    var denied = false

    func load() async { info = try? await API.get("/api/v1/notify", query: []) }

    func save() {
        guard let i = info, let csrf = i.csrf else { return }
        var f = ["csrf": csrf, "watch_default": String(i.watchDefault ?? 0)]
        if i.tgDeals == true { f["tg_deals"] = "1" }
        if i.tgWeekly == true { f["tg_weekly"] = "1" }
        if i.tgExpiry == true { f["tg_expiry"] = "1" }
        let pairs = (i.watch ?? []).flatMap { [("w", $0.word), ("wmin", $0.min.map(String.init) ?? "")] }
        Task {
            await API.postPairs("/notify", f, list: pairs)
            await load()
        }
    }

    func setPhone(_ on: Bool) {
        info?.phoneOn = on
        denied = false
        Task {
            if on {
                if await Push.shared.enable() {
                    try? await Task.sleep(for: .seconds(2))     // токен від Apple приходить за мить — тоді сервер його знає
                } else {
                    denied = true
                }
            } else {
                await Push.shared.disable()
            }
            await load()
        }
    }

    func unlink() {
        guard let csrf = info?.csrf else { return }
        Task {
            await API.post("/notify", ["csrf": csrf, "action": "unlink"])
            await load()
        }
    }
}

struct NotifyView: View {
    @State private var model = NotifyModel()
    @State private var word = ""

    var body: some View {
        Form {
            if let i = model.info {
                if i.phoneReady == true {
                    Section {
                        Toggle("На телефон", isOn: Binding(get: { i.phoneOn ?? false }, set: { model.setPhone($0) }))
                        if model.denied, let u = URL(string: UIApplication.openSettingsURLString) {
                            Link("Дозволити в Параметрах iPhone", destination: u)
                        }
                    } footer: {
                        Text("Знижки на ваші продукти, меню щопонеділка й що скоро зіпсується.")
                    }
                }
                if i.tgOn == true {
                    Section {
                        if i.linked == true {
                            Label("Telegram підключено", systemImage: "checkmark.circle.fill")
                            Button("Відключити Telegram", role: .destructive) { model.unlink() }
                        } else if let s = i.startUrl, let u = URL(string: s) {
                            Link(destination: u) { Label("Підключити Telegram", systemImage: "paperplane") }
                        }
                    } header: { Text("Telegram") } footer: {
                        Text("Бот надсилатиме акції на ваші продукти й меню тижня. Підключили — поверніться сюди й потягніть донизу, щоб оновити.")
                    }
                    if i.linked == true {
                        Section("Що надсилати") {
                            Toggle("Акції на мої продукти", isOn: bind(\.tgDeals))
                            Toggle("Меню на тиждень", isOn: bind(\.tgWeekly))
                            if i.expiryOn == true { Toggle("Що скоро зіпсується", isOn: bind(\.tgExpiry)) }
                        }
                    }
                }
                Section {
                    ForEach(i.watch ?? []) { w in
                        HStack { Text(w.word); Spacer(); if let m = w.min { Text("від −\(m)%").foregroundStyle(.secondary) } }
                    }
                    .onDelete { idx in
                        model.info?.watch?.remove(atOffsets: idx)
                        model.save()
                    }
                    HStack {
                        TextField("Слово: кава, сир, підгузки…", text: $word).submitLabel(.done).onSubmit(addWord)
                        Button("Додати", action: addWord).disabled(word.trimmingCharacters(in: .whitespaces).isEmpty)
                    }
                } header: { Text("Стежити за акціями") } footer: {
                    Text("Повідомимо, коли в «Сільпо» з'явиться знижка на ці продукти.")
                }
            } else {
                ProgressView()
            }
        }
        .scrollContentBackground(.hidden)
        .background(Theme.bg.ignoresSafeArea())
        .navigationTitle("Сповіщення")
        .navigationBarTitleDisplayMode(.inline)
        .refreshable { await model.load() }
        .task { if model.info == nil { await model.load() } }
    }

    private func bind(_ k: WritableKeyPath<NotifyInfo, Bool?>) -> Binding<Bool> {
        Binding(get: { model.info?[keyPath: k] ?? false }, set: { v in
            model.info?[keyPath: k] = v
            model.save()
        })
    }

    private func addWord() {
        let w = word.trimmingCharacters(in: .whitespaces)
        guard !w.isEmpty, model.info != nil else { return }
        if model.info?.watch == nil { model.info?.watch = [] }
        if !(model.info?.watch?.contains(where: { $0.word.lowercased() == w.lowercased() }) ?? false) {
            model.info?.watch?.append(WatchWord(word: w, min: nil))
            model.save()
        }
        word = ""
    }
}
