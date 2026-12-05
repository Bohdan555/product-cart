import SwiftUI

/// Число на кошику-персонажі (як на сайті): скільки продуктів зі списку тижня ще купити, а якщо списку ще немає —
/// скільки товарів у кошику «Сільпо». 0 — кошик порожній і сумний.
@Observable
@MainActor
final class CartBadge {
    static let shared = CartBadge()
    var n: Int = UserDefaults.standard.integer(forKey: "list-n")

    /// список тижня порахував, скільки ще купити (WeekView)
    func setList(_ count: Int) {
        n = count
        UserDefaults.standard.set(count, forKey: "list-n")
        UserDefaults.standard.set(true, forKey: "list-n-known")
    }

    func refresh() async {
        guard !UserDefaults.standard.bool(forKey: "list-n-known") else { return }   // є наш список — значок показує його
        struct C: Decodable { let n: Int? }
        if let c: C = try? await API.get("/silpo/cart/count", query: []), let v = c.n { n = v }
    }
}

/// Кошик-персонаж «Кошик 2026»: порожній — сірий і сумний, є продукти — помаранчевий і веселий, з числом.
/// Малюнок — той самий, що в шапці сайту (viewBox 48×44).
struct BasketMascot: View {
    var count: Int
    private let brand = Color(red: 1.0, green: 0.353, blue: 0.122)

    var body: some View {
        let full = count > 0
        Canvas { ctx, size in
            ctx.scaleBy(x: size.width / 48, y: size.height / 44)
            let ink: Color = full ? brand : .secondary
            var handle = Path()
            handle.move(to: CGPoint(x: 14, y: 15))
            handle.addCurve(to: CGPoint(x: 24, y: 5), control1: CGPoint(x: 14, y: 9), control2: CGPoint(x: 18.5, y: 5))
            handle.addCurve(to: CGPoint(x: 34, y: 15), control1: CGPoint(x: 29.5, y: 5), control2: CGPoint(x: 34, y: 9))
            ctx.stroke(handle, with: .color(ink), style: StrokeStyle(lineWidth: 2.4, lineCap: .round))
            var body = Path()
            body.move(to: CGPoint(x: 5, y: 15))
            body.addLine(to: CGPoint(x: 43, y: 15))
            body.addLine(to: CGPoint(x: 39, y: 37))
            body.addQuadCurve(to: CGPoint(x: 35, y: 40), control: CGPoint(x: 38.4, y: 40))
            body.addLine(to: CGPoint(x: 13, y: 40))
            body.addQuadCurve(to: CGPoint(x: 9, y: 37), control: CGPoint(x: 9.6, y: 40))
            body.closeSubpath()
            if full { ctx.fill(body, with: .color(brand)) }
            ctx.stroke(body, with: .color(ink), style: StrokeStyle(lineWidth: 2.4, lineJoin: .round))
            let eye: Color = full ? .white : .secondary
            ctx.fill(Path(ellipseIn: CGRect(x: 16, y: 22, width: 4, height: 4)), with: .color(eye))
            ctx.fill(Path(ellipseIn: CGRect(x: 28, y: 22, width: 4, height: 4)), with: .color(eye))
            var mouth = Path()
            if full {          // усмішка
                mouth.move(to: CGPoint(x: 17, y: 30))
                mouth.addCurve(to: CGPoint(x: 31, y: 30), control1: CGPoint(x: 20, y: 34.5), control2: CGPoint(x: 28, y: 34.5))
                mouth.closeSubpath()
                ctx.fill(mouth, with: .color(.white))
            } else {           // сумний
                mouth.move(to: CGPoint(x: 18, y: 33))
                mouth.addCurve(to: CGPoint(x: 30, y: 33), control1: CGPoint(x: 21, y: 30), control2: CGPoint(x: 27, y: 30))
                ctx.stroke(mouth, with: .color(.secondary), style: StrokeStyle(lineWidth: 2.2, lineCap: .round))
            }
        }
        .frame(width: 48, height: 44)
        .overlay(alignment: .topTrailing) {
            if full {
                Text(count > 99 ? "99+" : "\(count)")
                    .font(.system(size: 11, weight: .bold)).monospacedDigit()
                    .foregroundStyle(Color(.systemBackground))
                    .padding(.horizontal, 5).frame(minWidth: 18, minHeight: 18)
                    .background(Capsule().fill(Color.primary))
                    .offset(x: 4, y: -2)
            }
        }
        .scaleEffect(full ? 1 : 0.98)
        .animation(.spring(response: 0.35, dampingFraction: 0.5), value: full)
        .accessibilityElement()
        .accessibilityLabel(full ? "Кошик: \(count)" : "Кошик")
    }
}

/// Шапка «КОШИК» з персонажем (головна, «Рецепти»): дотик — кошик (список покупок тижня).
struct KoshykHeader: View {
    var open: (Route) -> Void
    @State private var badge = CartBadge.shared

    var body: some View {
        HStack {
            Text("КОШИК").font(.system(size: 20, weight: .regular)).tracking(2)
            Spacer()
            Button { open(.week(cart: true)) } label: { BasketMascot(count: badge.n) }
                .buttonStyle(PressStyle())
                .frame(minWidth: 48, minHeight: 48)
        }
        .task { await badge.refresh() }
    }
}
