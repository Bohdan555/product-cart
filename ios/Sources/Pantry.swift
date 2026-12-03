import SwiftUI
import PhotosUI

struct PantryItem: Decodable, Identifiable, Hashable {
    let key: String
    let name: String
    let emoji: String
    let date: String
    let manual: Bool
    let left: Int?
    let label: String
    var id: String { key }
}

struct PantryGroup: Decodable, Identifiable {
    let id: String
    let title: String
    let items: [PantryItem]
}

struct PantryResponse: Decodable {
    let guest: Bool
    let csrf: String?
    let groups: [PantryGroup]
    let other: [String]
    let cook: String?
}

struct ScanItem: Decodable, Identifiable, Hashable {
    let name: String
    let ingredient: String
    let emoji: String?
    let label: String?
    var id: String { ingredient + name }
}

struct ScanResult: Decodable { let items: [ScanItem] }

/// «Що є вдома»: GET /api/v1/pantry; додати — POST /pantry/add, прибрати — /pantry/remove, термін — /fridge/expiry,
/// фото холодильника чи чека — /fridge/scan (фото не зберігаємо). Ті самі дії, що й на сайті.
@Observable
@MainActor
final class PantryModel {
    var data: PantryResponse?
    var error: String?
    var hint: String?
    var scanning = false
    var scanned: [ScanItem] = []

    func load() async {
        do { data = try await API.get("/api/v1/pantry", query: []) } catch { self.error = "Не вдалося завантажити. Перевірте інтернет." }
    }

    func add(text: String) async {
        let t = text.trimmingCharacters(in: .whitespaces)
        guard !t.isEmpty, let csrf = data?.csrf else { return }
        guard let r: ParseResult = try? await API.get("/api/v1/today/parse", query: [URLQueryItem(name: "text", value: t)]) else { return }
        await API.postPairs("/pantry/add", ["csrf": csrf], list: r.keys.map { ("key", $0) } + r.others.map { ("other", $0) })
        hint = r.keys.isEmpty && r.others.isEmpty ? "Не знайшли продуктів" : "Додали: \(r.keys.count + r.others.count)"
        await load()
    }

    func add(keys: [String], others: [String]) async {
        guard let csrf = data?.csrf else { return }
        await API.postPairs("/pantry/add", ["csrf": csrf], list: keys.map { ("key", $0) } + others.map { ("other", $0) })
        scanned = []
        await load()
    }

    func remove(key: String? = nil, other: String? = nil) async {
        guard let csrf = data?.csrf else { return }
        var f = ["csrf": csrf]
        if let key { f["key"] = key }
        if let other { f["other"] = other }
        await API.post("/pantry/remove", f)
        await load()
    }

    func setDate(_ key: String, _ d: Date?) async {
        guard let csrf = data?.csrf else { return }
        let iso = d.map { ISO8601DateFormatter.string(from: $0, timeZone: .current, formatOptions: [.withFullDate]) } ?? ""
        await API.post("/fridge/expiry", ["csrf": csrf, "key": key, "date": iso])
        await load()
    }

    func scan(_ image: Data, receipt: Bool) async {
        guard let csrf = data?.csrf else { return }
        scanning = true
        defer { scanning = false }
        do {
            let r: ScanResult = try await API.upload("/fridge/scan", form: ["csrf": csrf, "kind": receipt ? "receipt" : "fridge"], file: image)
            scanned = r.items
            hint = r.items.isEmpty ? "На фото продуктів не знайшли" : nil
        } catch let m as APIMessage {
            hint = m.error
        } catch {
            hint = "Не вдалося розпізнати фото. Спробуйте ще раз або додайте вручну."
        }
    }
}

struct PantryView: View {
    var open: (Route) -> Void
    @State private var model = PantryModel()
    @State private var typed = ""
    @State private var photo: PhotosPickerItem?
    @State private var receipt = false
    @State private var camera = false
    @State private var dating: PantryItem?

    var body: some View {
        List {
            if let d = model.data {
                if d.guest {
                    Text("Увійдіть, щоб пам'ятати, що є вдома, і готувати з цього.")
                    Button("Увійти") { open(.register) }
                } else {
                    addSection
                    if !model.scanned.isEmpty { scannedSection }
                    ForEach(d.groups) { g in
                        Section(g.title) {
                            ForEach(g.items) { i in
                                Button { dating = i } label: {
                                    HStack {
                                        Text("\(i.emoji) \(i.name)").foregroundStyle(.primary)
                                        Spacer()
                                        Text(i.label).font(.footnote).foregroundStyle((i.left ?? 9) <= 1 ? Color.orange : .secondary)
                                    }
                                }
                                .swipeActions { Button("Немає", role: .destructive) { Task { await model.remove(key: i.key) } } }
                            }
                        }
                    }
                    if !d.other.isEmpty {
                        Section("Інше") {
                            ForEach(d.other, id: \.self) { o in
                                Text(o).swipeActions { Button("Немає", role: .destructive) { Task { await model.remove(other: o) } } }
                            }
                        }
                    }
                    if d.groups.isEmpty && d.other.isEmpty {
                        Text("Поки порожньо. Скажіть чи напишіть, що є, або сфотографуйте холодильник.").foregroundStyle(.secondary)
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
        .navigationTitle("Що є вдома")
        .navigationBarTitleDisplayMode(.inline)
        .refreshable { await model.load() }
        .task { if model.data == nil { await model.load() } }
        .safeAreaInset(edge: .bottom) {
            if let cook = model.data?.cook {
                Button { open(.deck(Config.url(cook))) } label: {
                    Text("Що приготувати з цього").font(.headline).frame(maxWidth: .infinity, minHeight: 56)
                }
                .buttonStyle(CapsuleStyle())
                .padding(.horizontal, 16).padding(.bottom, 8)
            }
        }
        .onChange(of: photo) { _, item in
            guard let item else { return }
            Task {
                if let data = try? await item.loadTransferable(type: Data.self), let jpeg = UIImage(data: data)?.jpegData(compressionQuality: 0.7) {
                    await model.scan(jpeg, receipt: receipt)
                }
                photo = nil
            }
        }
        .fullScreenCover(isPresented: $camera) {
            CameraPicker { img in
                camera = false
                if let jpeg = img?.jpegData(compressionQuality: 0.7) { Task { await model.scan(jpeg, receipt: receipt) } }
            }
            .ignoresSafeArea()
        }
        .sheet(item: $dating) { i in
            ExpirySheet(item: i) { d in
                dating = nil
                Task { await model.setDate(i.key, d) }
            }
            .presentationDetents([.medium])
        }
    }

    private var addSection: some View {
        Section {
            HStack {
                TextField("Напишіть: «яйця, рис, сир»", text: $typed)
                    .submitLabel(.done)
                    .onSubmit { Task { await model.add(text: typed); typed = "" } }
                if model.scanning { ProgressView() }
            }
            Menu {
                Button { receipt = false; camera = true } label: { Label("Сфотографувати холодильник", systemImage: "camera") }
                Button { receipt = true; camera = true } label: { Label("Сфотографувати чек", systemImage: "doc.text.viewfinder") }
            } label: { Label("Фото холодильника чи чека", systemImage: "camera") }
            PhotosPicker(selection: $photo, matching: .images) { Label("Вибрати фото з галереї", systemImage: "photo") }
            if let h = model.hint { Text(h).font(.footnote).foregroundStyle(.secondary) }
        }
    }

    private var scannedSection: some View {
        Section("Знайшли на фото") {
            ForEach(model.scanned) { s in
                Text("\(s.emoji ?? "") \(s.label ?? s.name)")
            }
            Button {
                let keys = model.scanned.filter { $0.ingredient != "other" }.map(\.ingredient)
                let others = model.scanned.filter { $0.ingredient == "other" }.map(\.name)
                Task { await model.add(keys: keys, others: others) }
            } label: { Label("Додати все", systemImage: "plus.circle.fill") }
            Button("Скасувати", role: .cancel) { model.scanned = [] }
        }
    }
}

/// «Вжити до»: дата з упаковки (або орієнтовно — за видом продукту).
struct ExpirySheet: View {
    let item: PantryItem
    var save: (Date?) -> Void
    @State private var date = Date()

    var body: some View {
        NavigationStack {
            Form {
                DatePicker("Вжити до", selection: $date, in: Date().addingTimeInterval(-30 * 86400)...Date().addingTimeInterval(730 * 86400),
                           displayedComponents: .date)
                    .datePickerStyle(.graphical)
                Button("Зберегти дату") { save(date) }
                if item.manual { Button("Орієнтовно, за видом продукту") { save(nil) } }
            }
            .navigationTitle("\(item.emoji) \(item.name)")
            .navigationBarTitleDisplayMode(.inline)
        }
        .onAppear {
            if let d = ISO8601DateFormatter().date(from: item.date + "T12:00:00Z") { date = d }
        }
    }
}

/// Камера iPhone (UIImagePickerController) — для фото холодильника чи чека.
struct CameraPicker: UIViewControllerRepresentable {
    var done: (UIImage?) -> Void

    func makeCoordinator() -> Coord { Coord(done: done) }

    func makeUIViewController(context: Context) -> UIImagePickerController {
        let p = UIImagePickerController()
        p.sourceType = UIImagePickerController.isSourceTypeAvailable(.camera) ? .camera : .photoLibrary
        p.delegate = context.coordinator
        return p
    }

    func updateUIViewController(_ vc: UIImagePickerController, context: Context) {}

    final class Coord: NSObject, UIImagePickerControllerDelegate, UINavigationControllerDelegate {
        let done: (UIImage?) -> Void
        init(done: @escaping (UIImage?) -> Void) { self.done = done }
        func imagePickerController(_ picker: UIImagePickerController, didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey: Any]) {
            done(info[.originalImage] as? UIImage)
        }
        func imagePickerControllerDidCancel(_ picker: UIImagePickerController) { done(nil) }
    }
}
