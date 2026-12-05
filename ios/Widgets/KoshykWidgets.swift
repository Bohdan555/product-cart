import ActivityKit
import SwiftUI
import WidgetKit

@main
struct KoshykWidgets: WidgetBundle {
    var body: some Widget {
        CookTimerLive()
    }
}

/// Таймер готування: заблокований екран і Dynamic Island. Помаранчевий — колір «радості» Кошика 2026.
struct CookTimerLive: Widget {
    private let orange = Color(red: 1.0, green: 0.353, blue: 0.122)

    var body: some WidgetConfiguration {
        ActivityConfiguration(for: CookTimerAttributes.self) { ctx in
            let now = Date()
            HStack(spacing: 14) {
                Text(ctx.attributes.emoji).font(.system(size: 40))
                VStack(alignment: .leading, spacing: 2) {
                    Text(ctx.attributes.dish).font(.headline).lineLimit(1)
                    Text(ctx.attributes.label).font(.subheadline).foregroundStyle(.secondary).lineLimit(2)
                }
                Spacer(minLength: 8)
                Text(timerInterval: now...max(now, ctx.state.ends), countsDown: true)
                    .font(.system(size: 34, weight: .semibold).monospacedDigit())
                    .foregroundStyle(orange)
                    .multilineTextAlignment(.trailing)
                    .frame(width: 112)
            }
            .padding(16)
            .activityBackgroundTint(Color.black.opacity(0.78))
            .activitySystemActionForegroundColor(orange)
        } dynamicIsland: { ctx in
            let now = Date()
            return DynamicIsland {
                DynamicIslandExpandedRegion(.leading) {
                    Text(ctx.attributes.emoji).font(.system(size: 34)).padding(.leading, 4)
                }
                DynamicIslandExpandedRegion(.trailing) {
                    Text(timerInterval: now...max(now, ctx.state.ends), countsDown: true)
                        .font(.system(size: 30, weight: .semibold).monospacedDigit())
                        .foregroundStyle(orange)
                        .multilineTextAlignment(.trailing)
                        .frame(width: 100)
                }
                DynamicIslandExpandedRegion(.bottom) {
                    Text("\(ctx.attributes.dish) · \(ctx.attributes.label)")
                        .font(.subheadline)
                        .lineLimit(1)
                        .foregroundStyle(.secondary)
                }
            } compactLeading: {
                Text(ctx.attributes.emoji)
            } compactTrailing: {
                Text(timerInterval: now...max(now, ctx.state.ends), countsDown: true)
                    .monospacedDigit()
                    .foregroundStyle(orange)
                    .frame(width: 46)
            } minimal: {
                Text(ctx.attributes.emoji)
            }
        }
    }
}
