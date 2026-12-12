import SwiftUI

/// Картка страви 2026 (Figma 289:10157): фото на всю «пігулку», під нею сяйво (розмита копія фото),
/// внизу — сильне розмиття лише під кнопками (готова розмита копія з сервера, телефон не розмиває сам),
/// назва по центру й два тихі рядки. Під час тягання — слово «Не моє» / «Готую».
struct CardView: View {
    let card: DeckCard
    /// -1…1: куди нахилена картка (для слова й легкого затемнення)
    var lean: CGFloat = 0

    var body: some View {
        GeometryReader { g in
            let w = g.size.width, h = g.size.height
            let radius = min(99, w * 0.26)
            ZStack(alignment: .bottom) {
                Remote(url: card.photo, emoji: card.emoji)
                    .frame(width: w, height: h)
                    .clipped()
                if card.photoBlur != nil || card.photo != nil {
                    // готова розмита копія з сервера; для фото з самого сайту — розмиваємо тут (лише смужка під кнопками)
                    Remote(url: card.photoBlur ?? card.photo, emoji: nil)
                        .frame(width: w, height: h)
                        .blur(radius: card.photoBlur == nil ? 24 : 0, opaque: true)
                        .clipped()
                        .mask(
                            LinearGradient(stops: [
                                .init(color: .clear, location: 0),
                                .init(color: .clear, location: max(0, 1 - 96 / h)),
                                .init(color: .black, location: max(0, 1 - 68 / h)),
                                .init(color: .black, location: 1),
                            ], startPoint: .top, endPoint: .bottom)
                        )
                }
                // лише м'яка пляма під назвою й ціною (обрав власник 12.12, варіант Б): фото не сіріє
                EllipticalGradient(colors: [.black.opacity(0.32), .black.opacity(0)], center: .center,
                                   startRadiusFraction: 0, endRadiusFraction: 0.5)
                    .frame(width: w * 1.68, height: h * 0.48)
                    .position(x: w / 2, y: h * 0.74)
                    .allowsHitTesting(false)
                LinearGradient(stops: [     // і під кнопками — щоб не зливались із розмиттям
                    .init(color: .black.opacity(0), location: max(0, 1 - 120 / h)),
                    .init(color: .black.opacity(0.28), location: max(0, 1 - 70 / h)),
                    .init(color: .black.opacity(0.32), location: 1),
                ], startPoint: .top, endPoint: .bottom)
                .allowsHitTesting(false)
                Color.black.opacity(abs(lean) * 0.28).allowsHitTesting(false)
                VStack(spacing: 6) {
                    Text(card.title)
                        .font(.system(size: 20, weight: .semibold))
                        .multilineTextAlignment(.center)
                        .lineLimit(2)
                    VStack(spacing: 0) {
                        Text(card.buyCount == 0 ? "є все потрібне" : "докупити \(card.buyCount) ~ \(card.buyText)")
                        Text(card.hint.map { "\(card.minutes) хв · \($0)" } ?? "\(card.minutes) хв")
                    }
                    .font(.system(size: 14))
                    .opacity(0.92)
                }
                .foregroundStyle(Theme.onPhoto)
                .shadow(color: .black.opacity(0.55), radius: 2, y: 1)
                .shadow(color: .black.opacity(0.55), radius: 9, y: 2)
                .padding(.horizontal, 28)
                .padding(.bottom, 96)
                decisionWord(h: h)
            }
            .frame(width: w, height: h)
            .clipShape(RoundedRectangle(cornerRadius: radius, style: .continuous))
            .overlay(alignment: .topTrailing) { shareButton.padding(.top, 28).padding(.trailing, 28) }
            .background(glow(w: w, h: h))
            .shadow(color: .black.opacity(0.18), radius: 24, y: 14)
            .accessibilityElement(children: .combine)
            .accessibilityHint("Свайп вліво — не моє, вправо — готую")
        }
    }

    private func decisionWord(h: CGFloat) -> some View {
        ZStack {
            Text("Не моє").opacity(Double(min(1, max(0, -lean) * 1.8)))
            Text("Готую").opacity(Double(min(1, max(0, lean) * 1.8)))
        }
        .font(.system(size: 44, weight: .heavy))
        .foregroundStyle(.white)
        .shadow(color: .black.opacity(0.55), radius: 15, y: 4)
        .frame(maxHeight: .infinity, alignment: .top)
        .padding(.top, h * 0.18)
        .allowsHitTesting(false)
    }

    @ViewBuilder
    private var shareButton: some View {
        if let url = URL(string: card.shareUrl) {
            ShareLink(item: url, subject: Text(card.title), message: Text("\(card.title) — рецепт з «Кошика»")) {
                Image(systemName: "square.and.arrow.up")
                    .font(.system(size: 17, weight: .medium))
                    .foregroundStyle(.primary)
                    .frame(width: 44, height: 44)
                    .background(.ultraThinMaterial, in: Circle())
            }
            .accessibilityLabel("Поділитися рецептом")
        }
    }

    @ViewBuilder
    private func glow(w: CGFloat, h: CGFloat) -> some View {
        if let glow = card.photoGlow {
            Remote(url: glow, emoji: nil)
                .frame(width: w + 64, height: h + 100)
                .clipped()
                .mask(RadialGradient(stops: [
                    .init(color: .black, location: 0.35),
                    .init(color: .black.opacity(0.55), location: 0.65),
                    .init(color: .black.opacity(0.15), location: 0.85),
                    .init(color: .clear, location: 1),
                ], center: .center, startRadius: 0, endRadius: max(w, h) * 0.62))
                .opacity(0.45)
                .allowsHitTesting(false)
        }
    }
}

/// Фото з мережі з кешем (URLCache) і м'якою появою; без фото — емодзі страви.
struct Remote: View {
    let url: String?
    let emoji: String?

    var body: some View {
        if let s = url, let u = URL(string: s) {
            AsyncImage(url: u, transaction: Transaction(animation: .easeOut(duration: 0.25))) { phase in
                switch phase {
                case .success(let img):
                    img.resizable().scaledToFill()
                default:
                    placeholder
                }
            }
        } else {
            placeholder
        }
    }

    private var placeholder: some View {
        ZStack {
            Rectangle().fill(Color(white: 0.22))
            if let emoji { Text(emoji).font(.system(size: 110)) }
        }
    }
}
