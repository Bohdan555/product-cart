import SwiftUI
import CoreLocation

struct SilpoStore: Decodable, Identifiable, Hashable {
    let id: String
    let title: String
    let address: String
    let km: Double?
}

struct SilpoInfo: Decodable {
    let guest: Bool
    let csrf: String?
    let linked: Bool
    let storeId: String?
    let storeTitle: String?
    let stores: [SilpoStore]
    let error: String?
}

/// Одне визначення місця (лише щоб знайти найближчий магазин; ніде не зберігаємо).
@MainActor
final class OneLocation: NSObject, CLLocationManagerDelegate {
    private let manager = CLLocationManager()
    private var done: ((CLLocation?) -> Void)?

    func get() async -> CLLocation? {
        await withCheckedContinuation { c in
            done = { c.resume(returning: $0) }
            manager.delegate = self
            manager.desiredAccuracy = kCLLocationAccuracyHundredMeters
            if manager.authorizationStatus == .notDetermined { manager.requestWhenInUseAuthorization() }
            else { manager.requestLocation() }
        }
    }

    private func finish(_ l: CLLocation?) {
        done?(l)
        done = nil
    }

    nonisolated func locationManagerDidChangeAuthorization(_ m: CLLocationManager) {
        Task { @MainActor in
            switch m.authorizationStatus {
            case .authorizedWhenInUse, .authorizedAlways: m.requestLocation()
            case .denied, .restricted: self.finish(nil)
            default: break
            }
        }
    }

    nonisolated func locationManager(_ m: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        let l = locations.last
        Task { @MainActor in self.finish(l) }
    }

    nonisolated func locationManager(_ m: CLLocationManager, didFailWithError error: Error) {
        Task { @MainActor in self.finish(nil) }
    }
}

/// «Сільпо»: підключення (вхід — у вбудованому вікні з тими ж куками), обраний магазин, найближчі й пошук за адресою.
@Observable
@MainActor
final class SilpoModel {
    var info: SilpoInfo?
    var searching = false
    var message: String?

    func load(_ q: [URLQueryItem] = []) async {
        do {
            info = try await API.get("/api/v1/silpo", query: q)
            message = info?.error
        } catch {
            message = "«Сільпо» не відповіло. Спробуйте ще раз."
        }
        searching = false
    }

    func nearest() async {
        searching = true
        guard let l = await OneLocation().get() else {
            searching = false
            message = "Дозвольте геолокацію в Параметрах → Кошик або знайдіть магазин за адресою"
            return
        }
        await load([URLQueryItem(name: "lat", value: String(format: "%.3f", l.coordinate.latitude)),
                    URLQueryItem(name: "lon", value: String(format: "%.3f", l.coordinate.longitude))])
    }

    func search(_ text: String) async {
        let t = text.trimmingCharacters(in: .whitespaces)
        guard !t.isEmpty else { return }
        searching = true
        await load([URLQueryItem(name: "q", value: t)])
    }

    func choose(_ s: SilpoStore) async {
        guard let csrf = info?.csrf else { return }
        await API.post("/silpo/store", ["csrf": csrf, "store_id": s.id, "store_title": s.title])
        await load()
    }

    func disconnect() async {
        guard let csrf = info?.csrf else { return }
        await API.post("/silpo/disconnect", ["csrf": csrf])
        await load()
    }
}

struct SilpoView: View {
    var open: (Route) -> Void
    @State private var model = SilpoModel()
    @State private var connecting = false
    @State private var query = ""

    var body: some View {
        Form {
            if let i = model.info {
                if i.guest {
                    Section {
                        Text("Увійдіть у «Кошик», щоб підключити свій «Сільпо»: ціни вашого магазину й кошик в один дотик.")
                        Button("Увійти") { open(.web(Config.url("/register"))) }
                    }
                } else if !i.linked {
                    Section {
                        VStack(alignment: .leading, spacing: 10) {
                            Text("Підключіть «Сільпо»").font(.title3.weight(.semibold))
                            Text("Ціни й акції вашого магазину в рецептах і меню, а список покупок — у кошик «Сільпо» одним дотиком. Вхід — на сторінці «Сільпо», пароль ми не бачимо.")
                                .foregroundStyle(.secondary)
                        }
                        .padding(.vertical, 6)
                        Button { connecting = true } label: {
                            Text("Підключити «Сільпо»").font(.headline).frame(maxWidth: .infinity, minHeight: 50)
                        }
                        .buttonStyle(CapsuleStyle())
                        .listRowBackground(Color.clear)
                    }
                } else {
                    Section("Мій магазин") {
                        Label(i.storeTitle ?? "Ще не обрано", systemImage: "storefront")
                    }
                    Section {
                        Button {
                            Task { await model.nearest() }
                        } label: {
                            Label("Найближчі до мене", systemImage: "location")
                        }
                        HStack {
                            TextField("Місто або частина адреси", text: $query)
                                .submitLabel(.search)
                                .onSubmit { Task { await model.search(query) } }
                            if model.searching { ProgressView() }
                        }
                    } header: { Text("Змінити магазин") }
                    if !i.stores.isEmpty {
                        Section {
                            ForEach(i.stores) { s in
                                Button { Task { await model.choose(s) } } label: {
                                    HStack {
                                        VStack(alignment: .leading, spacing: 2) {
                                            Text(s.title).foregroundStyle(.primary)
                                            if !s.address.isEmpty, s.address != s.title { Text(s.address).font(.footnote).foregroundStyle(.secondary) }
                                        }
                                        Spacer()
                                        if let km = s.km { Text(String(format: "%.1f км", km).replacingOccurrences(of: ".", with: ",")).font(.footnote).foregroundStyle(.secondary) }
                                        if s.id == i.storeId { Image(systemName: "checkmark").foregroundStyle(.orange) }
                                    }
                                }
                            }
                        }
                    }
                    Section {
                        Button("Відключити «Сільпо»", role: .destructive) { Task { await model.disconnect() } }
                    }
                }
                if let m = model.message { Section { Text(m).foregroundStyle(.orange) } }
            } else {
                ProgressView().frame(maxWidth: .infinity)
            }
        }
        .scrollContentBackground(.hidden)
        .background(Theme.bg.ignoresSafeArea())
        .navigationTitle("«Сільпо»")
        .navigationBarTitleDisplayMode(.inline)
        .task { if model.info == nil { await model.load() } }
        .sheet(isPresented: $connecting) {
            NavigationStack {
                WebScreen(url: Config.url("/silpo/connect/app?csrf=\(model.info?.csrf ?? "")"),
                          stopAt: ["/silpo", "/list", "/me", "/", "/menu", "/buy"],
                          onStop: { url in
                              connecting = false
                              let err = URLComponents(url: url, resolvingAgainstBaseURL: true)?.queryItems?.first(where: { $0.name == "error" })?.value
                              Task {
                                  await model.load()
                                  if let err { model.message = err }
                              }
                          })
                    .navigationTitle("Вхід у «Сільпо»")
                    .navigationBarTitleDisplayMode(.inline)
                    .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Скасувати") { connecting = false } } }
            }
        }
    }
}
