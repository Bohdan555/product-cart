import SwiftUI

struct BodyOption: Decodable, Identifiable {
    let key: String
    let name: String
    var note: String? = nil
    var id: String { key }
}

struct BodyData: Codable {
    var sex: String
    var age: Int
    var height: Int
    var weight: Double
    var activity: String
    var goal: String
}

struct NormInfo: Decodable {
    let body: BodyData?
    let norm: Nutrition?
    let meals: [String: Int]?
    let activity: [BodyOption]
    let goals: [BodyOption]
}

/// «Моя норма»: дані тіла → денна норма КБЖУ (рахує сервер, menu.daily_norm) → страви підбираються ближче до неї.
/// Це дані про здоров'я: зберігаємо лише зі згодою (POST /profile/body з health_consent).
struct BodyView: View {
    var initial: NormInfo?
    var consent: Bool
    var csrf: String
    var onSaved: () -> Void = {}
    @State private var info: NormInfo?
    @State private var sex = ""
    @State private var age = ""
    @State private var height = ""
    @State private var weight = ""
    @State private var activity = ""
    @State private var goal = ""
    @State private var agree = false
    @State private var error: String?
    @State private var busy = false
    @State private var askDelete = false

    var body: some View {
        Form {
            if let n = info?.norm { Section { normCard(n) } footer: { Text("Страви, ближчі до цих калорій, тепер показуємо першими — у колоді, меню тижня й «Рецептах».") } }
            else { Section { Text("Вкажіть свої дані — порахуємо денну норму калорій і підбиратимемо страви під неї.") } }
            Section {
                Picker("Стать", selection: $sex) { Text("Жінка").tag("f"); Text("Чоловік").tag("m") }.pickerStyle(.segmented)
                field("Вік", $age, "років", .numberPad)
                field("Зріст", $height, "см", .numberPad)
                field("Вага", $weight, "кг", .decimalPad)
            }
            Section("Активність") {
                Picker("Активність", selection: $activity) {
                    ForEach(info?.activity ?? []) { a in
                        VStack(alignment: .leading) { Text(a.name); if let n = a.note { Text(n).font(.footnote).foregroundStyle(.secondary) } }.tag(a.key)
                    }
                }
                .pickerStyle(.inline).labelsHidden()
            }
            Section("Мета") {
                Picker("Мета", selection: $goal) { ForEach(info?.goals ?? []) { Text($0.name).tag($0.key) } }.pickerStyle(.segmented)
            }
            Section {
                if !consent { Toggle("Дозволяю використовувати ці дані для підбору страв", isOn: $agree) }
                if let e = error { Text(e).foregroundStyle(.orange) }
                Button { save() } label: {
                    Group { if busy { ProgressView() } else { Text(info?.norm == nil ? "Порахувати" : "Зберегти").font(.headline) } }
                        .frame(maxWidth: .infinity, minHeight: 50)
                }
                .buttonStyle(CapsuleStyle())
                .listRowInsets(EdgeInsets()).listRowBackground(Color.clear)
                .disabled(busy || sex.isEmpty || activity.isEmpty || goal.isEmpty)
            } footer: {
                Text("Це дані про здоров'я. Використовуємо їх лише для підбору страв і нікому не передаємо. Норма орієнтовна й не замінює пораду лікаря.")
            }
            if info?.body != nil {
                Section { Button("Видалити мої дані", role: .destructive) { askDelete = true }.frame(maxWidth: .infinity) }
            }
        }
        .scrollContentBackground(.hidden)
        .background(Theme.bg.ignoresSafeArea())
        .navigationTitle("Моя норма")
        .sensoryFeedback(.success, trigger: info?.norm?.kcal)
        .confirmationDialog("Видалити ваші дані й норму?", isPresented: $askDelete, titleVisibility: .visible) {
            Button("Видалити", role: .destructive) { send(["op": "delete"]) }
        }
        .onAppear { if info == nil { apply(initial) } }
        // цифрова клавіатура без «Готово»: кнопка над нею, гортання ховає; шторку закрили з відкритою клавіатурою —
        // ховаємо її, інакше нижнє меню застосунку лишається піднятим на висоту клавіатури
        .scrollDismissesKeyboard(.interactively)
        .toolbar { ToolbarItemGroup(placement: .keyboard) { Spacer(); Button("Готово") { hideKeyboard() } } }
        .onDisappear { hideKeyboard() }
    }

    private func normCard(_ n: Nutrition) -> some View {
        VStack(spacing: 10) {
            Text(n.kcal.formatted(.number.locale(Locale(identifier: "uk_UA")))).font(.system(size: 40, weight: .light)).monospacedDigit()
            Text("ккал на день").font(.subheadline).foregroundStyle(.secondary)
            HStack {
                cell(n.p, "білки, г"); cell(n.f, "жири, г"); cell(n.c, "вуглеводи, г")
            }
            if let m = info?.meals, let b = m["breakfast"], let l = m["lunch"], let d = m["dinner"] {
                Text("Сніданок ≈ \(b) · обід ≈ \(l) · вечеря ≈ \(d) ккал").font(.footnote).foregroundStyle(.secondary)
            }
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 6)
    }

    private func cell(_ v: Int, _ t: String) -> some View {
        VStack(spacing: 2) { Text("\(v)").font(.system(size: 22, weight: .light)).monospacedDigit(); Text(t).font(.caption).foregroundStyle(.secondary) }
            .frame(maxWidth: .infinity)
    }

    private func field(_ title: String, _ value: Binding<String>, _ unit: String, _ kb: UIKeyboardType) -> some View {
        HStack {
            Text(title)
            Spacer()
            TextField("", text: value).keyboardType(kb).multilineTextAlignment(.trailing).frame(width: 80).monospacedDigit()
            Text(unit).foregroundStyle(.secondary).frame(width: 40, alignment: .leading)
        }
    }

    private func apply(_ i: NormInfo?) {
        info = i
        guard let b = i?.body else { return }
        sex = b.sex; age = "\(b.age)"; height = "\(b.height)"
        weight = b.weight == b.weight.rounded() ? "\(Int(b.weight))" : String(b.weight).replacingOccurrences(of: ".", with: ",")
        activity = b.activity; goal = b.goal
    }

    private func save() {
        var f = ["sex": sex, "age": age, "height": height, "weight": weight, "activity": activity, "goal": goal]
        if agree { f["health_consent"] = "1" }
        send(f)
    }

    private func send(_ form: [String: String]) {
        busy = true
        error = nil
        Task {
            do {
                let i: NormInfo = try await API.postJSON("/profile/body", form.merging(["csrf": csrf]) { a, _ in a })
                apply(i)
                if i.body == nil { sex = ""; age = ""; height = ""; weight = ""; activity = ""; goal = "" }
                onSaved()
            } catch let m as APIMessage {
                error = m.error
            } catch {
                self.error = "Немає зв'язку. Спробуйте ще."
            }
            busy = false
        }
    }
}

/// Сховати клавіатуру (будь-яке поле в застосунку).
@MainActor func hideKeyboard() {
    UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
}
