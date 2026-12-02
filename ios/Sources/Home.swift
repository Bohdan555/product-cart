import SwiftUI

struct HomeInfo: Decodable {
    let guest: Bool
    let people: Int
    let meal: String
    let go: [String: String]
}

/// Головна «Що готуємо?»: заголовок за часом доби, два перемикачі й одна кнопка «Готувати».
/// Куди веде (як на сайті): сьогодні + вдома → «Що є вдома»; сьогодні + новеньке → колода; тиждень → меню/запаси (поки сайт).
struct HomeView: View {
    var open: (Route) -> Void
    @AppStorage("hx.when") private var when = "today"
    @AppStorage("hx.what") private var what = "home"
    @State private var info: HomeInfo?

    private var part: (title: String, meal: String, glow: Color) {
        let h = Calendar.current.component(.hour, from: .now)
        switch h {
        case 5..<11: return ("Що на сніданок?", "breakfast", Color(red: 1.0, green: 0.72, blue: 0.45))
        case 11..<16: return ("Що на обід?", "dinner", Color(red: 1.0, green: 0.62, blue: 0.35))
        case 16..<22: return ("Що на вечерю?", "dinner", Color(red: 1.0, green: 0.42, blue: 0.24))
        default: return ("Чим перекусити?", "dinner", Color(red: 0.55, green: 0.45, blue: 0.9))
        }
    }

    var body: some View {
        VStack(spacing: 18) {
            Spacer(minLength: 20)
            Text(part.title)
                .font(.system(size: 36, weight: .light))
                .multilineTextAlignment(.center)
                .padding(.bottom, 12)
            segment(["today": "На сьогодні", "week": "На тиждень"], order: ["today", "week"], value: $when)
            segment(["home": "З того, що є вдома", "new": "Щось новеньке"], order: ["home", "new"], value: $what)
            Button(action: go) {
                Text("Готувати").font(.headline).frame(maxWidth: .infinity, minHeight: 56)
            }
            .buttonStyle(CapsuleStyle())
            .padding(.top, 6)
            Spacer()
            Spacer()
        }
        .padding(.horizontal, 16)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background {
            ZStack {
                Theme.bg
                RadialGradient(colors: [part.glow.opacity(0.45), part.glow.opacity(0.12), .clear],
                               center: UnitPoint(x: 0.5, y: 0.36), startRadius: 10, endRadius: 320)
            }
            .ignoresSafeArea()
        }
        .sensoryFeedback(.selection, trigger: when + what)
        .task { info = try? await API.get("/api/v1/home", query: []) }
    }

    private func segment(_ titles: [String: String], order: [String], value: Binding<String>) -> some View {
        HStack(spacing: 4) {
            ForEach(order, id: \.self) { k in
                Button {
                    withAnimation(.spring(response: 0.3, dampingFraction: 0.8)) { value.wrappedValue = k }
                } label: {
                    Text(titles[k] ?? k)
                        .font(.system(size: 16, weight: value.wrappedValue == k ? .semibold : .regular))
                        .foregroundStyle(value.wrappedValue == k ? Color.primary : Color.secondary)
                        .frame(maxWidth: .infinity, minHeight: 48)
                        .background {
                            if value.wrappedValue == k {
                                Capsule().fill(Color(.systemBackground)).shadow(color: .black.opacity(0.08), radius: 6, y: 2)
                            }
                        }
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(value.wrappedValue == k ? .isSelected : [])
            }
        }
        .padding(4)
        .background(Capsule().fill(Color.primary.opacity(0.06)))
    }

    private func go() {
        let people = info?.people ?? 2
        switch (when, what) {
        case ("today", "home"):
            open(.today)
        case ("today", _):
            open(.deck(Config.url("/today/dishes?t=60&n=\(people)&meal=\(part.meal)")))
        case (_, "home"):
            if (info?.go["week-home"] ?? "/menu") == "/menu" { open(.week(cart: false)) }
            else { open(.web(Config.url(info?.go["week-home"] ?? "/pantry"))) }
        default:
            open(.week(cart: false))
        }
    }
}
