import SwiftUI

struct FamilyPerson: Decodable, Identifiable {
    let id: Int
    let name: String
    var owner: Bool? = nil
    var me: Bool? = nil
}

struct FamilyState: Decodable {
    let role: String          // alone | owner | member
    let people: [FamilyPerson]
    let link: String?
    let max: Int
    let csrf: String
}

/// Сім'я: GET /api/v1/family; запросити, прибрати, вийти — ті самі POST, що й на сайті (відповідь — JSON зі станом).
@Observable
@MainActor
final class FamilyModel {
    var state: FamilyState?
    var error: String?
    var busy = false

    func load() async {
        if UserDefaults.standard.bool(forKey: "demoFamily") {     // знімки екрана в симуляторі (гість — сім'ї немає)
            state = FamilyState(role: "owner", people: [FamilyPerson(id: 2, name: "andrii"), FamilyPerson(id: 3, name: "sofiia")],
                                link: "https://my-product-cart-ua.vercel.app/f/demo", max: 7, csrf: "")
            return
        }
        do {
            state = try await API.get("/api/v1/family", query: [])
            error = nil
        } catch {
            if state == nil { self.error = "Не вдалося завантажити. Перевірте інтернет." }
        }
    }

    func act(_ path: String, _ extra: [String: String] = [:]) async {
        guard let s = state, !busy else { return }
        busy = true
        defer { busy = false }
        do {
            state = try await API.postJSON(path, extra.merging(["csrf": s.csrf]) { a, _ in a })
            error = nil
        } catch let m as APIMessage {
            error = m.error
        } catch {
            self.error = "Немає зв'язку. Спробуйте ще."
        }
    }

    /// Посилання-запрошення: є — те саме, немає — створюємо.
    func inviteLink() async -> URL? {
        if let l = state?.link, let u = URL(string: l) { return u }
        await act("/family/invite")
        return state?.link.flatMap(URL.init(string:))
    }
}

struct FamilyView: View {
    var open: (Route) -> Void
    @State private var model = FamilyModel()
    @State private var shareURL: URL?
    @State private var confirm: FamilyPerson?
    @State private var askLeave = false
    @State private var askRenew = false
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Text("Сім'я").font(.system(size: 34, weight: .light))
                if let s = model.state {
                    content(s)
                } else if let e = model.error {
                    Text(e)
                    Button("Спробувати ще") { Task { await model.load() } }.buttonStyle(.borderedProminent).tint(.primary)
                } else {
                    ProgressView().frame(maxWidth: .infinity).padding(.top, 60)
                }
            }
            .padding(.horizontal, 16)
            .padding(.bottom, 24)
        }
        .background(Theme.bg.ignoresSafeArea())
        .navigationBarTitleDisplayMode(.inline)
        .refreshable { await model.load() }
        .task { if model.state == nil { await model.load() } }
        .sheet(item: Binding(get: { shareURL.map(ShareBox.init) }, set: { if $0 == nil { shareURL = nil } })) { box in
            ShareSheet(items: [Self.inviteText, box.url]).presentationDetents([.medium, .large])
        }
        .confirmationDialog("Прибрати \(confirm?.name ?? "") із сім'ї?", isPresented: Binding(get: { confirm != nil }, set: { if !$0 { confirm = nil } }),
                            titleVisibility: .visible) {
            Button("Прибрати", role: .destructive) {
                if let p = confirm { Task { await model.act("/family/leave", ["id": String(p.id)]) } }
            }
        }
        .confirmationDialog("Вийти з сім'ї? Ви знову бачитимете своє меню.", isPresented: $askLeave, titleVisibility: .visible) {
            Button("Вийти", role: .destructive) { Task { await model.act("/family/leave") } }
        }
        .confirmationDialog("Старе посилання перестане працювати.", isPresented: $askRenew, titleVisibility: .visible) {
            Button("Нове посилання") { Task { await model.act("/family/invite", ["renew": "1"]) } }
        }
        .sensoryFeedback(.success, trigger: model.state?.people.count)
    }

    static let inviteText = "Давай складати меню й список покупок разом у Кошику"

    @ViewBuilder
    private func content(_ s: FamilyState) -> some View {
        if let e = model.error {
            Text(e).font(.subheadline).padding(12).frame(maxWidth: .infinity, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: 14).fill(Color(.secondarySystemGroupedBackground)))
        }
        if s.role == "alone" {
            Text("Одне меню й один список покупок на всіх. Хтось купив — галочка знімається в усіх одразу.")
                .font(.body)
            VStack(alignment: .leading, spacing: 14) {
                how("calendar", "Спільне меню тижня — заміни страв бачать усі")
                how("cart", "Один кошик: хто в магазині, той відмічає куплене")
                how("storefront", "Замовити в «Сільпо» може будь-хто зі свого акаунта")
            }
            .padding(.vertical, 4)
        } else {
            VStack(spacing: 0) {
                ForEach(Array(people(s).enumerated()), id: \.element.id) { i, p in
                    if i > 0 { Divider().padding(.leading, 64) }
                    personRow(p, removable: s.role == "owner" && p.owner != true && p.me != true)
                }
            }
            .background(RoundedRectangle(cornerRadius: 20, style: .continuous).fill(Color(.secondarySystemGroupedBackground)))
            Text(s.role == "member" ? "Меню тижня й кошик — спільні з сім'єю. Смаки й закладки лишаються вашими."
                                    : "Усі бачать ваше меню тижня й один кошик. Смаки й закладки в кожного свої.")
                .font(.footnote).foregroundStyle(.secondary).padding(.horizontal, 4)
        }
        VStack(spacing: 10) {
            if s.role == "member" {
                Button { open(.week(cart: true)) } label: { big("Відкрити кошик") }.buttonStyle(CapsuleStyle())
                Button(role: .destructive) { askLeave = true } label: { Text("Вийти з сім'ї").frame(maxWidth: .infinity, minHeight: 44) }
            } else {
                Button {
                    Task { if let u = await model.inviteLink() { shareURL = u } }
                } label: {
                    Group { if model.busy { ProgressView() } else { Text(s.role == "owner" ? "Запросити ще" : "Запросити") } }
                        .font(.headline).frame(maxWidth: .infinity, minHeight: 56)
                }
                .buttonStyle(CapsuleStyle())
                .disabled(model.busy || s.people.count + 1 >= s.max)
                if s.link != nil {
                    Button("Нове посилання") { askRenew = true }.foregroundStyle(.secondary).frame(minHeight: 44)
                }
            }
        }
        .padding(.top, 6)
    }

    /// Організатор — першим; для організатора «ви» — окремим рядком зверху.
    private func people(_ s: FamilyState) -> [FamilyPerson] {
        s.role == "owner" ? [FamilyPerson(id: -1, name: "Ви", owner: true, me: true)] + s.people : s.people
    }

    private func personRow(_ p: FamilyPerson, removable: Bool) -> some View {
        HStack(spacing: 12) {
            Text(String(p.name.prefix(1)).uppercased())
                .font(.system(size: 17, weight: .light))
                .foregroundStyle(Color(.systemBackground))
                .frame(width: 38, height: 38)
                .background(Circle().fill(Color.primary))
            Text(p.name).font(.body)
            Spacer()
            if p.owner == true { Text(p.me == true ? "ви · організатор" : "організатор").font(.subheadline).foregroundStyle(.secondary) }
            else if p.me == true { Text("ви").font(.subheadline).foregroundStyle(.secondary) }
            if removable {
                Button { confirm = p } label: { Image(systemName: "xmark").frame(width: 44, height: 44) }
                    .foregroundStyle(.secondary)
                    .accessibilityLabel("Прибрати \(p.name)")
            }
        }
        .padding(.horizontal, 14)
        .frame(minHeight: 60)
    }

    private func how(_ symbol: String, _ text: String) -> some View {
        HStack(spacing: 12) {
            Image(systemName: symbol).font(.title3).frame(width: 30)
            Text(text).font(.subheadline)
        }
    }

    private func big(_ t: String) -> some View {
        Text(t).font(.headline).frame(maxWidth: .infinity, minHeight: 56)
    }
}

private struct ShareBox: Identifiable {
    let url: URL
    var id: String { url.absoluteString }
}

/// Системне меню «Поділитися» (Повідомлення, Telegram, Viber…).
struct ShareSheet: UIViewControllerRepresentable {
    let items: [Any]
    func makeUIViewController(context: Context) -> UIActivityViewController {
        UIActivityViewController(activityItems: items, applicationActivities: nil)
    }
    func updateUIViewController(_ vc: UIActivityViewController, context: Context) {}
}
