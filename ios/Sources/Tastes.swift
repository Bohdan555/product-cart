import SwiftUI

struct TasteCard: Decodable, Identifiable, Equatable {
    let id: String
    let title: String
    let emoji: String
    let photo: String?
    var state: String
}

struct TastesResponse: Decodable {
    let csrf: String
    let guest: Bool
    let likes: Int
    let dislikes: Int
    let cards: [TasteCard]
}

/// Анкета смаків: GET /api/v1/tastes; кожна відповідь — POST /tastes (like / no / skip / undo), як свайп на сайті.
@Observable
@MainActor
final class TastesModel {
    var cards: [TasteCard] = []
    var done: [(card: TasteCard, answer: String)] = []
    var csrf = ""
    var loading = true
    var error: String?
    var total = 0

    var likes: Int { done.filter { $0.answer == "like" }.count + base.likes }
    var dislikes: Int { done.filter { $0.answer == "no" }.count + base.no }
    private var base = (likes: 0, no: 0)

    func load() async {
        do {
            let d: TastesResponse = try await API.get("/api/v1/tastes", query: [])
            csrf = d.csrf
            total = d.cards.count
            cards = d.cards.filter { $0.state.isEmpty }            // спершу — ще не оцінені
            base = (d.likes, d.dislikes)
            done = []
            error = nil
        } catch {
            self.error = "Не вдалося завантажити анкету. Перевірте інтернет."
        }
        loading = false
    }

    func answer(_ c: TasteCard, _ a: String) {
        cards.removeAll { $0.id == c.id }
        done.append((c, a))
        let token = csrf
        Task { await API.post("/tastes", ["csrf": token, a: c.id]) }
    }

    func undo() {
        guard let last = done.popLast() else { return }
        cards.insert(last.card, at: 0)
        let token = csrf
        Task { await API.post("/tastes", ["csrf": token, "undo": last.card.id]) }
    }

    /// Пройти анкету ще раз (усі картки, з того самого місця)
    func restart() async {
        loading = true
        await load()
        if cards.isEmpty, let d: TastesResponse = try? await API.get("/api/v1/tastes", query: []) { cards = d.cards }
    }
}

struct TastesView: View {
    @State private var model = TastesModel()
    @State private var drag: CGSize = .zero
    @State private var flying = false
    @State private var decisions = 0
    /// поріг свайпу: -1 «не їм», 1 «смакує», 2 «пропустити» — відпустите й зарахується (тоді — «клац»)
    @State private var armed = 0
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(spacing: 14) {
            Text("Що вам смакує?").font(.system(size: 30, weight: .light))
            if model.total > 0 {
                Text("Смакує \(model.likes) · Не їм \(model.dislikes)")
                    .font(.subheadline).foregroundStyle(.secondary).monospacedDigit()
            }
            GeometryReader { geo in
                ZStack(alignment: .bottom) {
                    if model.loading {
                        ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
                    } else if let e = model.error {
                        Text(e).multilineTextAlignment(.center).frame(maxWidth: .infinity, maxHeight: .infinity)
                    } else if model.cards.isEmpty {
                        finished
                    } else {
                        stack(geo.size)
                        buttons.padding(.bottom, 22)
                    }
                }
            }
            .padding(.horizontal, 6)
            .padding(.bottom, 8)
        }
        .padding(.horizontal, 16)
        .background(Theme.bg.ignoresSafeArea())
        .navigationBarTitleDisplayMode(.inline)
        .sensoryFeedback(.impact(weight: .light), trigger: decisions)
        .sensoryFeedback(trigger: armed) { _, now in
            now != 0 ? .impact(weight: .medium, intensity: 0.9) : (flying ? nil : .impact(weight: .light, intensity: 0.4))
        }
        .task { if model.total == 0 { await model.load() } }
    }

    private var finished: some View {
        VStack(spacing: 16) {
            Text("Готово!").font(.title2.weight(.semibold))
            Text("Підбиратимемо страви з тим, що смакує, і без того, що не їсте.")
                .multilineTextAlignment(.center).foregroundStyle(.secondary)
            Button { dismiss() } label: { Text("Далі").font(.headline).frame(maxWidth: .infinity, minHeight: 54) }
                .buttonStyle(CapsuleStyle())
            Button("Пройти ще раз") { Task { await model.restart() } }.font(.subheadline)
        }
        .padding(.horizontal, 12)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    private func stack(_ size: CGSize) -> some View {
        let shown = Array(model.cards.prefix(2).enumerated())
        let progress = min(1, abs(drag.width) / (size.width * 0.45))
        return ZStack {
            ForEach(shown.reversed(), id: \.element.id) { i, c in
                let top = i == 0
                tasteCard(c, lean: top ? max(-1, min(1, drag.width / 110)) : 0, up: top ? min(0, drag.height) : 0, size: size)
                    .scaleEffect(top ? 1 : 0.95 + 0.05 * progress)
                    .offset(y: top ? 0 : 12 * (1 - progress))
                    .offset(top ? drag : .zero)
                    .rotationEffect(.degrees(top ? Double(drag.width / 20) : 0), anchor: .bottom)
                    .zIndex(top ? 1 : 0)
                    .allowsHitTesting(top && !flying)
                    .gesture(DragGesture(minimumDistance: 8)
                        .onChanged { v in
                            drag = v.translation
                            let far = min(110, size.width * 0.28), t = v.translation
                            let now = (t.height < -140 && abs(t.width) < far) ? 2 : (t.width > far ? 1 : (t.width < -far ? -1 : 0))
                            if now != armed { armed = now }
                        }
                        .onEnded { v in
                            armed = 0
                            let far = min(110, size.width * 0.28)
                            let px = v.predictedEndTranslation.width, py = v.predictedEndTranslation.height
                            let tx = v.translation.width, ty = v.translation.height
                            if (py < -160 || ty < -140) && abs(px) < far { fly(c, "skip") }
                            else if px < -far || tx < -far { fly(c, "no") }
                            else if px > far || tx > far { fly(c, "like") }
                            else { withAnimation(.spring(response: 0.42, dampingFraction: 0.72)) { drag = .zero } }
                        })
            }
        }
    }

    private func tasteCard(_ c: TasteCard, lean: CGFloat, up: CGFloat, size: CGSize) -> some View {
        ZStack(alignment: .bottom) {
            Remote(url: c.photo, emoji: c.emoji)
                .frame(width: size.width, height: size.height)
                .clipped()
            LinearGradient(colors: [.clear, .black.opacity(0.55)], startPoint: .center, endPoint: .bottom)
            Text(c.title)
                .font(.system(size: 30, weight: .semibold))
                .foregroundStyle(Theme.onPhoto)
                .shadow(color: .black.opacity(0.4), radius: 8)
                .padding(.bottom, 100)
            ZStack {
                Text("Не їм").opacity(Double(min(1, max(0, -lean) * 1.8)))
                Text("Смакує").opacity(Double(min(1, max(0, lean) * 1.8)))
                Text("Пропустити").opacity(Double(min(1, max(0, -up / 120))))
            }
            .font(.system(size: 42, weight: .heavy))
            .foregroundStyle(.white)
            .shadow(color: .black.opacity(0.55), radius: 15, y: 4)
            .frame(maxHeight: .infinity, alignment: .top)
            .padding(.top, size.height * 0.18)
        }
        .frame(width: size.width, height: size.height)
        .clipShape(RoundedRectangle(cornerRadius: min(99, size.width * 0.26), style: .continuous))
        .shadow(color: .black.opacity(0.18), radius: 24, y: 14)
        .accessibilityElement(children: .combine)
        .accessibilityLabel(c.title)
        .accessibilityHint("Вправо — смакує, вліво — не їм, угору — пропустити")
    }

    private var buttons: some View {
        HStack(spacing: 40) {
            round("xmark", "Не їм") { if let c = model.cards.first { fly(c, "no") } }
            round("arrow.left", "Назад") {
                decisions += 1
                withAnimation(.spring(response: 0.4, dampingFraction: 0.8)) { model.undo() }
            }
            .disabled(model.done.isEmpty)
            .opacity(model.done.isEmpty ? 0.45 : 1)
            round("forward", "Пропустити") { if let c = model.cards.first { fly(c, "skip") } }
            round("heart", "Смакує") { if let c = model.cards.first { fly(c, "like") } }
        }
    }

    private func round(_ symbol: String, _ label: String, run: @escaping () -> Void) -> some View {
        Button(action: run) {
            Image(systemName: symbol)
                .font(.system(size: 18, weight: .medium))
                .foregroundStyle(Theme.onPhoto)
                .frame(width: 48, height: 48)
                .background(Circle().fill(Color.white.opacity(0.16)))
                .overlay(Circle().strokeBorder(Color.white.opacity(0.22), lineWidth: 1))
        }
        .buttonStyle(PressStyle())
        .accessibilityLabel(label)
    }

    private func fly(_ c: TasteCard, _ a: String) {
        guard !flying else { return }
        flying = true
        decisions += 1
        let target: CGSize = a == "skip" ? CGSize(width: 0, height: -900) : CGSize(width: a == "like" ? 700 : -700, height: drag.height + 40)
        withAnimation(.easeIn(duration: 0.22)) { drag = target }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.22) {
            model.answer(c, a)
            drag = .zero
            flying = false
        }
    }
}
