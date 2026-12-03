import SwiftUI

struct DishIng: Decodable, Hashable {
    var key: String
    var name: String
    var unit: String
    var qty: Double
}

struct MyDish: Decodable, Identifiable {
    var id: String?
    var title: String
    var emoji: String
    var minutes: Int
    var servings: Int
    var ing: [DishIng]
    var extra: [String]
    var steps: String
    var src: String?
    var host: String? = nil
}

struct IngChoice: Decodable, Identifiable, Hashable {
    let key: String
    let name: String
    let unit: String
    var id: String { key }
}

struct DishesResponse: Decodable {
    let guest: Bool
    let csrf: String?
    let mine: [MyDish]
    let inMenu: [String]?
    let choices: [IngChoice]
    let emojis: [String]
}

/// «Мої рецепти»: GET /api/v1/dishes; зберегти — POST /dishes (та сама форма, що й на сайті), імпорт — /api/v1/dishes/import.
@Observable
@MainActor
final class DishesModel {
    var data: DishesResponse?
    var error: String?

    func load() async {
        do { data = try await API.get("/api/v1/dishes", query: []) } catch { error = "Не вдалося завантажити. Перевірте інтернет." }
    }

    func save(_ d: MyDish, toMenu: Bool) async -> Bool {
        guard let csrf = data?.csrf else { return false }
        var form = ["csrf": csrf, "title": d.title, "emoji": d.emoji, "minutes": String(d.minutes), "servings": String(d.servings),
                    "extra": d.extra.joined(separator: ", "), "steps": d.steps, "src": d.src ?? ""]
        if let id = d.id { form["id"] = id }
        if toMenu { form["to_menu"] = "1" }
        let pairs = d.ing.flatMap { [("ing", $0.key), ("qty", String($0.qty))] }
        let ok = await API.postPairs("/dishes", form, list: pairs)
        await load()
        return ok
    }

    func delete(_ d: MyDish) async {
        guard let csrf = data?.csrf, let id = d.id else { return }
        await API.post("/dishes/delete", ["csrf": csrf, "id": id])
        await load()
    }

    func importURL(_ url: String) async throws -> MyDish {
        try await API.postJSON("/api/v1/dishes/import", ["csrf": data?.csrf ?? "", "url": url])
    }
}

struct MyDishesView: View {
    var open: (Route) -> Void
    @State private var model = DishesModel()
    @State private var editing: MyDish?
    @State private var importing = false
    @State private var link = ""
    @State private var importError: String?
    @State private var busy = false

    var body: some View {
        List {
            if let d = model.data {
                if d.guest {
                    Text("Увійдіть, щоб зберігати свої рецепти.")
                    Button("Увійти") { open(.web(Config.url("/register"))) }
                } else {
                    Section {
                        Button { editing = blank(d) } label: { Label("Свій рецепт", systemImage: "plus") }
                        Button { importing = true } label: { Label("З інтернету", systemImage: "link") }
                    }
                    if !d.mine.isEmpty {
                        Section("Мої рецепти") {
                            ForEach(d.mine) { m in
                                Button { editing = m } label: {
                                    HStack(spacing: 12) {
                                        Text(m.emoji).font(.title2)
                                        VStack(alignment: .leading) {
                                            Text(m.title).foregroundStyle(.primary)
                                            Text("\(m.minutes) хв · \(m.ing.count) \(plural(m.ing.count, "продукт", "продукти", "продуктів"))")
                                                .font(.footnote).foregroundStyle(.secondary)
                                        }
                                        Spacer()
                                        if d.inMenu?.contains(m.id ?? "") == true { Text("у меню").font(.caption).foregroundStyle(.orange) }
                                    }
                                }
                                .swipeActions {
                                    Button("Видалити", role: .destructive) { Task { await model.delete(m) } }
                                }
                            }
                        }
                    }
                }
            } else if let e = model.error {
                Text(e)
            } else {
                ProgressView()
            }
        }
        .scrollContentBackground(.hidden)
        .background(Theme.bg.ignoresSafeArea())
        .navigationTitle("Мої рецепти")
        .navigationBarTitleDisplayMode(.inline)
        .task { if model.data == nil { await model.load() } }
        .sheet(item: Binding(get: { editing.map { EditBox(dish: $0) } }, set: { if $0 == nil { editing = nil } })) { box in
            NavigationStack {
                DishEditor(dish: box.dish, choices: model.data?.choices ?? [], emojis: model.data?.emojis ?? ["🍲"]) { d, toMenu in
                    let ok = await model.save(d, toMenu: toMenu)
                    if ok { editing = nil }
                    return ok
                }
            }
        }
        .alert("Рецепт з інтернету", isPresented: $importing) {
            TextField("Посилання на рецепт", text: $link).keyboardType(.URL).textInputAutocapitalization(.never)
            Button("Скасувати", role: .cancel) { link = "" }
            Button("Імпортувати") { Task { await doImport() } }
        } message: { Text("Вставте посилання — продукти й кроки заповнимо, ви перевірите й збережете.") }
        .overlay { if busy { ProgressView("Розбираємо сторінку…").padding(24).background(.regularMaterial, in: RoundedRectangle(cornerRadius: 16)) } }
        .alert("Не вийшло", isPresented: Binding(get: { importError != nil }, set: { if !$0 { importError = nil } })) {
            Button("Добре", role: .cancel) {}
        } message: { Text(importError ?? "") }
    }

    private func blank(_ d: DishesResponse) -> MyDish {
        MyDish(id: nil, title: "", emoji: d.emojis.first ?? "🍲", minutes: 45, servings: 4, ing: [], extra: [], steps: "", src: nil)
    }

    private func doImport() async {
        busy = true
        defer { busy = false }
        do {
            editing = try await model.importURL(link)
            link = ""
        } catch let m as APIMessage {
            importError = m.error
        } catch {
            importError = "Не вдалося розібрати сторінку. Спробуйте інше посилання або заповніть вручну."
        }
    }
}

private struct EditBox: Identifiable {
    let dish: MyDish
    var id: String { dish.id ?? "new-\(dish.title)" }
}

/// Редактор своєї страви: назва, емодзі, час, порції, продукти з кількостями, «за смаком», кроки.
struct DishEditor: View {
    @State var dish: MyDish
    let choices: [IngChoice]
    let emojis: [String]
    var save: (MyDish, Bool) async -> Bool
    @State private var toMenu = false
    @State private var picking = false
    @State private var saving = false
    @State private var failed = false
    @State private var extraText = ""
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        Form {
            if let host = dish.host { Section { Text("Взяли з \(host) — перевірте продукти й кількості").font(.footnote) } }
            Section {
                TextField("Назва страви", text: $dish.title)
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 8) {
                        ForEach(emojis, id: \.self) { e in
                            Button { dish.emoji = e } label: {
                                Text(e).font(.title2).frame(width: 44, height: 44)
                                    .background(Circle().fill(dish.emoji == e ? Color.orange.opacity(0.25) : .clear))
                            }
                            .buttonStyle(.plain)
                        }
                    }
                }
                Stepper("Час: \(dish.minutes) хв", value: $dish.minutes, in: 5...240, step: 5)
                Stepper("Порцій: \(dish.servings)", value: $dish.servings, in: 1...12)
            }
            Section("Продукти") {
                ForEach($dish.ing, id: \.key) { $i in
                    HStack {
                        Text(i.name)
                        Spacer()
                        TextField("0", value: $i.qty, format: .number)
                            .keyboardType(.decimalPad).multilineTextAlignment(.trailing).frame(width: 70)
                        Text(i.unit).foregroundStyle(.secondary).frame(width: 30, alignment: .leading)
                    }
                }
                .onDelete { dish.ing.remove(atOffsets: $0) }
                Button { picking = true } label: { Label("Продукт", systemImage: "plus") }
            }
            Section {
                TextField("Спеції, соуси — через кому", text: $extraText)
            } header: { Text("За смаком") }
            Section("Кроки") {
                TextEditor(text: $dish.steps).frame(minHeight: 140)
            }
            Section { Toggle("Додати в меню тижня", isOn: $toMenu) }
            if failed { Section { Text("Додайте назву і хоча б один продукт.").foregroundStyle(.orange) } }
        }
        .navigationTitle(dish.id == nil ? "Новий рецепт" : "Рецепт")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .cancellationAction) { Button("Скасувати") { dismiss() } }
            ToolbarItem(placement: .confirmationAction) {
                Button("Зберегти") {
                    Task {
                        saving = true
                        var d = dish
                        d.extra = extraText.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
                        failed = !(await save(d, toMenu))
                        saving = false
                    }
                }
                .disabled(saving || dish.title.trimmingCharacters(in: .whitespaces).isEmpty)
            }
        }
        .onAppear { extraText = dish.extra.joined(separator: ", ") }
        .sheet(isPresented: $picking) {
            NavigationStack {
                IngPicker(choices: choices.filter { c in !dish.ing.contains(where: { $0.key == c.key }) }) { c in
                    dish.ing.append(DishIng(key: c.key, name: c.name, unit: c.unit, qty: c.unit == "шт" ? 1 : 100))
                    picking = false
                }
            }
        }
    }
}

struct IngPicker: View {
    let choices: [IngChoice]
    var pick: (IngChoice) -> Void
    @State private var q = ""

    var body: some View {
        List(choices.filter { q.isEmpty || $0.name.lowercased().contains(q.lowercased()) }) { c in
            Button(c.name) { pick(c) }.foregroundStyle(.primary)
        }
        .searchable(text: $q, placement: .navigationBarDrawer(displayMode: .always), prompt: "Знайти продукт")
        .navigationTitle("Продукт")
        .navigationBarTitleDisplayMode(.inline)
    }
}
