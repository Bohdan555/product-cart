import ActivityKit
import Foundation

/// Таймер готування для Live Activity (Dynamic Island і заблокований екран). Спільний для застосунку й розширення.
struct CookTimerAttributes: ActivityAttributes {
    public struct ContentState: Codable, Hashable {
        /// коли таймер закінчиться — відлік рахує сама система (Text(timerInterval:)), оновлювати не треба
        var ends: Date
    }

    var dish: String
    var label: String
    var emoji: String
}
