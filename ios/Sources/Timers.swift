import ActivityKit
import SwiftUI
import UserNotifications
import os

private let log = Logger(subsystem: "ua.koshyk.app", category: "timers")

/// Час у тексті кроку → хвилини: «20 хв», «5–7 хвилин» (беремо менше — краще перевірити раніше), «1,5 год», «годину»,
/// «півгодини», «хвилину». Немає часу — nil.
func stepMinutes(_ s: String) -> Int? {
    let t = s.lowercased()
    if t.range(of: #"пів\s*години|півгодини"#, options: .regularExpression) != nil { return 30 }
    if let r = t.range(of: #"(\d+(?:[.,]\d+)?)(?:\s*[–-]\s*\d+(?:[.,]\d+)?)?\s*(хв|год)"#, options: .regularExpression) {
        let m = String(t[r])
        let num = m.prefix { $0.isNumber || $0 == "," || $0 == "." }.replacingOccurrences(of: ",", with: ".")
        guard let v = Double(num), v > 0 else { return nil }
        let mins = m.contains("год") ? v * 60 : v
        return min(600, max(1, Int(mins.rounded())))
    }
    if t.range(of: #"(^|\s)годину(\s|[,.]|$)"#, options: .regularExpression) != nil { return 60 }
    if t.range(of: #"(^|\s)хвилину(\s|[,.]|$)"#, options: .regularExpression) != nil { return 1 }
    return nil
}

struct RunningTimer: Identifiable, Equatable {
    let id: UUID
    let dish: String
    let label: String
    let step: Int
    let ends: Date
    static func == (a: RunningTimer, b: RunningTimer) -> Bool { a.id == b.id }
}

/// Таймери готування: кілька одночасно. Кожен — Live Activity (Dynamic Island, заблокований екран) і локальне
/// сповіщення наприкінці (працює й коли застосунок закрито; push-сервер для цього не потрібен).
@Observable
@MainActor
final class Timers {
    static let shared = Timers()
    var running: [RunningTimer] = []
    /// щоразу, як таймер закінчився при відкритому застосунку — для вібро й повідомлення
    var finished = 0
    private var activities: [UUID: Activity<CookTimerAttributes>] = [:]

    /// ask — спитати дозвіл на сповіщення (iOS питає один раз, саме коли людина вперше запускає таймер)
    func start(dish: String, emoji: String, label: String, step: Int, minutes: Int, ask: Bool = true) {
        let id = UUID()
        let ends = Date().addingTimeInterval(TimeInterval(minutes * 60))
        running.append(RunningTimer(id: id, dish: dish, label: label, step: step, ends: ends))
        let enabled = ActivityAuthorizationInfo().areActivitiesEnabled
        log.notice("Таймер: Live Activities дозволені=\(enabled, privacy: .public)")
        if enabled {
            let attrs = CookTimerAttributes(dish: dish, label: label, emoji: emoji)
            do {
                let a = try Activity.request(attributes: attrs,
                                             content: .init(state: .init(ends: ends), staleDate: ends.addingTimeInterval(120)),
                                             pushType: nil)
                activities[id] = a
                log.notice("Таймер: Live Activity запущено \(a.id, privacy: .public)")
            } catch {
                log.error("Таймер: Live Activity не запустилась: \(String(describing: error), privacy: .public)")
            }
        }
        let center = UNUserNotificationCenter.current()
        if ask { center.requestAuthorization(options: [.alert, .sound]) { _, _ in } }
        let note = UNMutableNotificationContent()
        note.title = "⏱ \(dish)"
        note.body = "Час вийшов: \(label)"
        note.sound = .default
        center.add(UNNotificationRequest(identifier: id.uuidString, content: note,
                                         trigger: UNTimeIntervalNotificationTrigger(timeInterval: TimeInterval(minutes * 60), repeats: false)))
        Task { [weak self] in
            try? await Task.sleep(for: .seconds(minutes * 60))
            self?.finish(id)
        }
    }

    func cancel(_ t: RunningTimer) {
        UNUserNotificationCenter.current().removePendingNotificationRequests(withIdentifiers: [t.id.uuidString])
        end(t.id, immediately: true)
    }

    func timer(forStep step: Int, dish: String) -> RunningTimer? {
        running.first { $0.step == step && $0.dish == dish }
    }

    private func finish(_ id: UUID) {
        guard running.contains(where: { $0.id == id }) else { return }
        finished += 1
        end(id, immediately: false)
    }

    private func end(_ id: UUID, immediately: Bool) {
        running.removeAll { $0.id == id }
        if let a = activities.removeValue(forKey: id) {
            let final = ActivityContent(state: a.content.state, staleDate: nil)
            Task { await a.end(final, dismissalPolicy: immediately ? .immediate : .after(.now.addingTimeInterval(60))) }
        }
    }

    /// Після перезапуску застосунку: таймери, що вже минули, прибираємо з Dynamic Island.
    func cleanUp() {
        for a in Activity<CookTimerAttributes>.activities where a.content.state.ends < .now {
            Task { await a.end(nil, dismissalPolicy: .immediate) }
        }
    }
}

/// Сповіщення таймера показуємо й тоді, коли застосунок відкритий (банер і звук).
final class NotificationDelegate: NSObject, UNUserNotificationCenterDelegate {
    static let shared = NotificationDelegate()
    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification) async -> UNNotificationPresentationOptions {
        [.banner, .sound]
    }
}

/// Рядок запущених таймерів (у покроковому режимі): відлік і ✕.
struct TimersBar: View {
    @State private var timers = Timers.shared

    var body: some View {
        if !timers.running.isEmpty {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 8) {
                    ForEach(timers.running) { t in
                        let now = Date()
                        HStack(spacing: 8) {
                            Image(systemName: "timer")
                            Text(timerInterval: now...max(now, t.ends), countsDown: true).monospacedDigit()
                            Text(t.label).lineLimit(1).foregroundStyle(.secondary)
                            Button { timers.cancel(t) } label: { Image(systemName: "xmark").font(.caption.weight(.bold)) }
                                .accessibilityLabel("Зупинити таймер")
                        }
                        .font(.subheadline.weight(.semibold))
                        .padding(.horizontal, 14).padding(.vertical, 10)
                        .background(Capsule().fill(Color.orange.opacity(0.15)))
                        .foregroundStyle(.primary)
                    }
                }
                .padding(.horizontal, 16)
            }
        }
    }
}
