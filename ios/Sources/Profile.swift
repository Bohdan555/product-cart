import SwiftUI

struct Option: Decodable, Identifiable, Hashable {
    let key: String
    let name: String
    var id: String { key }
}

struct MeResponse: Decodable {
    struct Tastes: Decodable { let likes: Int; let dislikes: Int; let seen: Bool }
    struct Silpo: Decodable { let linked: Bool; let store: String? }
    let guest: Bool
    let email: String?
    let csrf: String
    var household: Int
    var maxMinutes: Int
    var diets: [String]
    var consent: Bool
    let dietOptions: [Option]
    var kitchen: [String]
    let kitchenOptions: [Option]
    let tastes: Tastes
    let mine: Int
    let silpo: Silpo
    let notify: String
}

struct DeleteResult: Decodable { let ok: Bool }

extension Notification.Name {
    /// вхід чи вихід — вебвкладки перезавантажуються з новими куками
    static let koshykAuth = Notification.Name("koshykAuth")
}

/// Профіль: GET /api/v1/me; зміни — POST /profile лише з потрібними полями (як шторки на сайті), зберігаються одразу.
@Observable
@MainActor
final class ProfileModel {
    var me: MeResponse?
    var error: String?
    var loginError: String?
    var busy = false

    func load() async {
        do {
            me = try await API.get("/api/v1/me", query: [])
            error = nil
        } catch {
            if me == nil { self.error = "Не вдалося завантажити профіль. Перевірте інтернет." }
        }
    }

    func save(_ fields: [String: String], list: [(String, String)] = []) {
        guard let m = me else { return }
        var form = fields
        form["csrf"] = m.csrf
        Task {
            await API.postPairs("/profile", form, list: list)
            await load()
        }
    }

    func setPeople(_ n: Int) {
        me?.household = n
        save(["household": String(n)])
    }

    func setMinutes(_ n: Int) {
        me?.maxMinutes = n
        save(["max_minutes": String(n)])
    }

    func setKitchen(_ keys: [String]) {
        me?.kitchen = keys
        save(["_f": "kitchen"], list: keys.map { ("kitchen", $0) })
    }

    func setDiets(_ keys: [String], consent: Bool) {
        me?.diets = keys
        me?.consent = consent
        save(consent ? ["health_consent": "1"] : ["_f": "diets"], list: keys.map { ("diets", $0) })
    }

    func login(email: String, password: String) async {
        busy = true
        loginError = nil
        let ok = await API.post("/login", ["email": email, "password": password])
        busy = false
        await load()
        if ok, me?.guest == false {
            NotificationCenter.default.post(name: .koshykAuth, object: nil)
        } else {
            loginError = "Неправильний email або пароль."
        }
    }

    /// Видалити акаунт і всі дані (POST /account/delete) — потім застосунок як для гостя.
    func deleteAccount() {
        guard let m = me else { return }
        Task {
            let _: DeleteResult? = try? await API.postJSON("/account/delete", ["csrf": m.csrf, "confirm": "1"])
            await load()
            NotificationCenter.default.post(name: .koshykAuth, object: nil)
        }
    }

    func logout() {
        guard let m = me else { return }
        Task {
            await API.post("/logout", ["csrf": m.csrf])
            await load()
            NotificationCenter.default.post(name: .koshykAuth, object: nil)
        }
    }
}

struct ProfileView: View {
    var open: (Route) -> Void
    @State private var model = ProfileModel()
    @State private var email = ""
    @State private var password = ""
    @State private var sheet: String?
    @State private var confirmDelete = false

    var body: some View {
        Group {
            if let me = model.me {
                form(me)
            } else if let err = model.error {
                VStack(spacing: 14) {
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
        .navigationTitle("Профіль")
        .task { if model.me == nil { await model.load() } }
        .confirmationDialog("Видалити акаунт?", isPresented: $confirmDelete, titleVisibility: .visible) {
            Button("Видалити акаунт і всі дані", role: .destructive) { model.deleteAccount() }
        } message: {
            Text("Профіль, смаки, «Мої рецепти», підключення «Сільпо» й сповіщення зникнуть назавжди.")
        }
        .sheet(isPresented: Binding(get: { sheet != nil }, set: { if !$0 { sheet = nil } })) {
            if let me = model.me { sheetView(me) }
        }
    }

    private func form(_ me: MeResponse) -> some View {
        Form {
            Section {
                if me.guest { guest } else { identity(me) }
            }
            Section("Харчування") {
                row("heart", "Смаки", me.tastes.seen ? "Смакує \(me.tastes.likes) · Не їм \(me.tastes.dislikes)" : "Свайпнути продукти") {
                    open(.tastes)
                }
                if me.guest {
                    row("person.2", "Нас", "\(me.household) \(plural(me.household, "людина", "людини", "людей"))") { open(.register) }
                } else {
                    Stepper(value: Binding(get: { me.household }, set: { model.setPeople($0) }), in: 1...12) {
                        Label { HStack { Text("Нас"); Spacer(); Text("\(me.household)").foregroundStyle(.secondary).monospacedDigit() } }
                        icon: { Image(systemName: "person.2") }
                    }
                    Picker(selection: Binding(get: { bucket(me.maxMinutes) }, set: { model.setMinutes($0) })) {
                        Text("30 хв").tag(30); Text("45 хв").tag(45); Text("60 хв").tag(60); Text("Більше").tag(90)
                    } label: { Label("Час на страву", systemImage: "clock") }
                    row("nosign", "Обмеження", me.diets.isEmpty ? "Немає" : names(me.diets, me.dietOptions)) { sheet = "diets" }
                    row("frying.pan", "Кухня", me.kitchen.isEmpty ? "Будь-яка" : names(me.kitchen, me.kitchenOptions)) { sheet = "kitchen" }
                }
            }
            Section("Рецепти й покупки") {
                row("book.closed", "Мої рецепти", me.mine > 0 ? "\(me.mine)" : "") { if me.guest { open(.register) } else { open(.dishes) } }
                row("storefront", "«Сільпо»", me.silpo.linked ? (me.silpo.store ?? "Підключено") : "Підключити") {
                    if me.guest { open(.register) } else { open(.silpo) }
                }
                row("bell", "Сповіщення", me.notify) { open(me.guest ? .register : .notify) }
            }
            Section {
                row("lock", "Приватність і дані", "") { open(.web(Config.url("/privacy"))) }
                if !me.guest {
                    Button("Вийти", role: .destructive) { model.logout() }
                    Button("Видалити акаунт", role: .destructive) { confirmDelete = true }
                }
            }
        }
        .scrollContentBackground(.hidden)
        .refreshable { await model.load() }
    }

    private var guest: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 14) {
                avatar(Image(systemName: "person"))
                VStack(alignment: .leading) {
                    Text("Гість").font(.headline)
                    Text("Увійдіть — і ціни будуть з вашого «Сільпо»").font(.footnote).foregroundStyle(.secondary)
                }
            }
            AppleSignInButton { Task { await model.load() } }
            Text("Продовжуючи, ви погоджуєтесь з умовами й політикою приватності")
                .font(.caption).foregroundStyle(.secondary).multilineTextAlignment(.center).frame(maxWidth: .infinity)
            Text("або з email").font(.footnote).foregroundStyle(.secondary).frame(maxWidth: .infinity)
            TextField("Email", text: $email)
                .textContentType(.username).keyboardType(.emailAddress).textInputAutocapitalization(.never).autocorrectionDisabled()
            SecureField("Пароль", text: $password).textContentType(.password)
            if let e = model.loginError { Text(e).font(.footnote).foregroundStyle(.orange) }
            Button {
                Task { await model.login(email: email, password: password) }
            } label: {
                Group { if model.busy { ProgressView() } else { Text("Увійти").font(.headline) } }
                    .frame(maxWidth: .infinity, minHeight: 50)
            }
            .buttonStyle(CapsuleStyle())
            .disabled(email.isEmpty || password.isEmpty || model.busy)
            Button("Створити профіль") { open(.register) }
                .frame(maxWidth: .infinity)
        }
        .padding(.vertical, 6)
    }

    private func identity(_ me: MeResponse) -> some View {
        HStack(spacing: 14) {
            avatar(Text(String((me.email ?? "?").prefix(1)).uppercased()).font(.system(size: 26, weight: .light)))
            VStack(alignment: .leading) {
                Text((me.email ?? "").components(separatedBy: "@").first ?? "").font(.headline)
                Text(me.email ?? "").font(.footnote).foregroundStyle(.secondary)
            }
        }
        .padding(.vertical, 4)
    }

    private func avatar<V: View>(_ v: V) -> some View {
        v.foregroundStyle(Color(.systemBackground)).frame(width: 56, height: 56).background(Circle().fill(Color.primary))
    }

    private func row(_ icon: String, _ title: String, _ value: String, run: @escaping () -> Void) -> some View {
        Button(action: run) {
            HStack {
                Label(title, systemImage: icon).foregroundStyle(.primary)
                Spacer()
                Text(value).foregroundStyle(.secondary).lineLimit(1)
                Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(.tertiary)
            }
        }
    }

    private func bucket(_ m: Int) -> Int { m <= 30 ? 30 : (m <= 45 ? 45 : (m <= 60 ? 60 : 90)) }

    private func names(_ keys: [String], _ opts: [Option]) -> String {
        opts.filter { keys.contains($0.key) }.map(\.name).joined(separator: ", ")
    }

    @ViewBuilder
    private func sheetView(_ me: MeResponse) -> some View {
        NavigationStack {
            if sheet == "kitchen" {
                TogglesSheet(title: "Кухня", options: me.kitchenOptions, selected: me.kitchen,
                             note: "Пропонуємо лише страви, які можна приготувати тим, що у вас є. Нічого не вибрано — підійде будь-яка.") {
                    model.setKitchen($0)
                }
            } else {
                DietsSheet(options: me.dietOptions, selected: me.diets, consent: me.consent) { keys, consent in
                    model.setDiets(keys, consent: consent)
                }
            }
        }
        .presentationDetents([.medium, .large])
        .presentationCornerRadius(28)
    }
}

/// Перемикачі, що зберігаються одразу (як шторки профілю на сайті).
struct TogglesSheet: View {
    let title: String
    let options: [Option]
    @State var selected: [String]
    let note: String
    var save: ([String]) -> Void

    var body: some View {
        Form {
            Section {
                ForEach(options) { o in
                    Toggle(o.name, isOn: Binding(get: { selected.contains(o.key) }, set: { on in
                        selected = on ? selected + [o.key] : selected.filter { $0 != o.key }
                        save(selected)
                    }))
                }
            } footer: { Text(note) }
        }
        .navigationTitle(title)
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// Обмеження харчування — дані про здоров'я: зберігаємо лише зі згодою (як на сайті).
struct DietsSheet: View {
    let options: [Option]
    @State var selected: [String]
    @State var consent: Bool
    var save: ([String], Bool) -> Void

    var body: some View {
        Form {
            Section {
                ForEach(options) { o in
                    Toggle(o.name.prefix(1).uppercased() + o.name.dropFirst(), isOn: Binding(get: { selected.contains(o.key) }, set: { on in
                        selected = on ? selected + [o.key] : selected.filter { $0 != o.key }
                        if consent || selected.isEmpty { save(selected, consent) }
                    }))
                }
            }
            if !selected.isEmpty {
                Section {
                    Toggle("Згоден(на) зберігати ці дані про харчування", isOn: Binding(get: { consent }, set: { on in
                        consent = on
                        save(on ? selected : [], on)
                    }))
                } footer: {
                    Text("Обмеження — дані про здоров'я. Зберігаємо їх лише з вашої згоди й використовуємо тільки для підбору страв.")
                }
            }
        }
        .navigationTitle("Обмеження")
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// Реєстрація: ті самі правила, що й на сайті (POST /register); після — вхід у всіх вкладках.
struct RegisterView: View {
    @State private var email = ""
    @State private var password = ""
    @State private var agree = false
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        Form {
            Section {
                AppleSignInButton { dismiss() }
                    .listRowBackground(Color.clear)
                    .listRowInsets(EdgeInsets())
            } footer: {
                Text("Продовжуючи з Apple, ви погоджуєтесь з умовами й політикою приватності.")
            }
            Section("Або з email") {
                TextField("Email", text: $email)
                    .textContentType(.username).keyboardType(.emailAddress).textInputAutocapitalization(.never).autocorrectionDisabled()
                SecureField("Пароль — щонайменше 8 символів", text: $password).textContentType(.newPassword)
            }
            Section {
                Toggle("Погоджуюсь з умовами й політикою приватності", isOn: $agree)
                Link("Прочитати умови й політику приватності", destination: Config.url("/privacy")).font(.footnote)
            }
            if let error { Section { Text(error).foregroundStyle(.orange) } }
            Section {
                Button {
                    Task { await submit() }
                } label: {
                    Group { if busy { ProgressView() } else { Text("Створити профіль").font(.headline) } }
                        .frame(maxWidth: .infinity, minHeight: 50)
                }
                .buttonStyle(CapsuleStyle())
                .disabled(busy)
                .listRowBackground(Color.clear)
            }
        }
        .scrollContentBackground(.hidden)
        .background(Theme.bg.ignoresSafeArea())
        .navigationTitle("Новий профіль")
        .navigationBarTitleDisplayMode(.inline)
    }

    private func submit() async {
        let e = email.trimmingCharacters(in: .whitespaces).lowercased()
        if !e.contains("@") { error = "Вкажіть правильну адресу email."; return }
        if password.count < 8 { error = "Пароль має бути щонайменше 8 символів."; return }
        if !agree { error = "Щоб продовжити, погодьтеся з умовами й політикою приватності."; return }
        busy = true
        defer { busy = false }
        let ok = await API.post("/register", ["email": e, "password": password, "agree": "1"])
        let me: MeResponse? = try? await API.get("/api/v1/me", query: [])
        if ok, me?.guest == false {
            NotificationCenter.default.post(name: .koshykAuth, object: nil)
            dismiss()
        } else {
            error = "Не вдалося створити профіль. Можливо, цей email уже зареєстровано — тоді увійдіть."
        }
    }
}
