import SwiftUI
import Speech
import AVFoundation

struct PantryWord: Decodable, Identifiable, Hashable {
    let key: String
    let name: String
    let emoji: String
    var id: String { key }
}

struct KitchenItem: Decodable, Identifiable, Hashable {
    let key: String
    let name: String
    var id: String { key }
}

struct TodayInfo: Decodable {
    let words: [PantryWord]
    let have: [String]
    let t: Int
    let n: Int
    let kit: [String]
    let kitchen: [KitchenItem]
}

struct ParseResult: Decodable {
    let keys: [String]
    let others: [String]
}

/// Диктування українською: системне розпізнавання iPhone (без сторонніх сервісів). Текст → сервер розбирає продукти.
@Observable
@MainActor
final class Dictation {
    var text = ""
    var listening = false
    var problem: String?
    private let engine = AVAudioEngine()
    private var request: SFSpeechAudioBufferRecognitionRequest?
    private var task: SFSpeechRecognitionTask?
    private let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "uk-UA"))

    func start() async {
        problem = nil
        let speech = await withCheckedContinuation { c in SFSpeechRecognizer.requestAuthorization { c.resume(returning: $0) } }
        guard speech == .authorized else { problem = "Дозвольте розпізнавання мовлення в Параметрах → Кошик"; return }
        guard await AVAudioApplication.requestRecordPermission() else { problem = "Дозвольте мікрофон у Параметрах → Кошик"; return }
        guard let recognizer, recognizer.isAvailable else { problem = "Розпізнавання мовлення зараз недоступне"; return }
        do {
            let session = AVAudioSession.sharedInstance()
            try session.setCategory(.record, mode: .measurement, options: .duckOthers)
            try session.setActive(true, options: .notifyOthersOnDeactivation)
            let req = SFSpeechAudioBufferRecognitionRequest()
            req.shouldReportPartialResults = true
            request = req
            let input = engine.inputNode
            input.removeTap(onBus: 0)
            input.installTap(onBus: 0, bufferSize: 1024, format: input.outputFormat(forBus: 0)) { buf, _ in req.append(buf) }
            engine.prepare()
            try engine.start()
            text = ""
            listening = true
            task = recognizer.recognitionTask(with: req) { [weak self] result, error in
                Task { @MainActor in
                    guard let self else { return }
                    if let result { self.text = result.bestTranscription.formattedString }
                    if error != nil || (result?.isFinal ?? false) { self.finish() }
                }
            }
        } catch {
            problem = "Не вдалося увімкнути мікрофон"
            finish()
        }
    }

    func stop() {
        request?.endAudio()
        finish()
    }

    private func finish() {
        guard listening || engine.isRunning else { return }
        engine.stop()
        engine.inputNode.removeTap(onBus: 0)
        task?.cancel()
        task = nil
        request = nil
        listening = false
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
    }
}

/// «Що є вдома»: сказати чи написати продукти (або вибрати), час і на скільки людей → нативна колода.
struct TodayView: View {
    var open: (Route) -> Void
    @State private var info: TodayInfo?
    @State private var have: [String] = []
    @State private var others: [String] = []
    @State private var minutes = 60
    @State private var people = 2
    @State private var typed = ""
    @State private var hint: String?
    @State private var dictation = Dictation()
    @FocusState private var typing: Bool

    private var byKey: [String: PantryWord] {
        Dictionary(uniqueKeysWithValues: (info?.words ?? []).map { ($0.key, $0) })
    }

    var body: some View {
        ScrollView {
            VStack(spacing: 18) {
                Text("Що є вдома?").font(.system(size: 34, weight: .light)).padding(.top, 8)
                Text(dictation.listening ? (dictation.text.isEmpty ? "Слухаю…" : dictation.text)
                     : "Скажіть, наприклад: «курка, рис і трохи сиру»")
                    .font(.body)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .frame(minHeight: 44)
                mic
                if let p = dictation.problem { Text(p).font(.footnote).foregroundStyle(.orange) }
                TextField("Написати продукти", text: $typed)
                    .focused($typing)
                    .submitLabel(.done)
                    .onSubmit { Task { await add(typed); typed = "" } }
                    .padding(.horizontal, 16)
                    .frame(minHeight: 50)
                    .background(RoundedRectangle(cornerRadius: 16, style: .continuous).fill(Color(.secondarySystemGroupedBackground)))
                if !typed.isEmpty { suggestions }
                if let hint { Text(hint).font(.footnote).foregroundStyle(.secondary) }
                chips
                settings
                Color.clear.frame(height: 80)
            }
            .padding(.horizontal, 16)
        }
        .scrollDismissesKeyboard(.interactively)
        .background(Theme.bg.ignoresSafeArea())
        .safeAreaInset(edge: .bottom) {
            Button(action: show) {
                Text(have.isEmpty ? "Показати будь-які страви" : "Показати страви · \(have.count)")
                    .font(.headline).frame(maxWidth: .infinity, minHeight: 56)
            }
            .buttonStyle(CapsuleStyle())
            .padding(.horizontal, 16)
            .padding(.bottom, 8)
        }
        .navigationBarTitleDisplayMode(.inline)
        .sensoryFeedback(.success, trigger: have.count)
        .task {
            guard info == nil else { return }
            if let i: TodayInfo = try? await API.get("/api/v1/today", query: []) {
                info = i
                have = i.have
                minutes = i.t
                people = i.n
            }
        }
        .onChange(of: dictation.listening) { was, now in
            if was && !now && !dictation.text.isEmpty { Task { await add(dictation.text) } }
        }
    }

    private var mic: some View {
        Button {
            if dictation.listening { dictation.stop() } else { Task { await dictation.start() } }
        } label: {
            Image(systemName: dictation.listening ? "stop.fill" : "mic.fill")
                .font(.system(size: 44, weight: .regular))
                .foregroundStyle(dictation.listening ? Color.white : Color.primary)
                .frame(width: 128, height: 128)
                .background(Circle().fill(dictation.listening ? Color.orange : Color(.secondarySystemGroupedBackground)))
                .overlay(Circle().strokeBorder(Color.primary.opacity(0.08)))
                .scaleEffect(dictation.listening ? 1.06 : 1)
                .animation(.spring(response: 0.35, dampingFraction: 0.6), value: dictation.listening)
        }
        .buttonStyle(PressStyle())
        .accessibilityLabel(dictation.listening ? "Зупинити" : "Говорити")
    }

    private var suggestions: some View {
        let q = typed.lowercased()
        let hits = (info?.words ?? []).filter { $0.name.lowercased().contains(q) && !have.contains($0.key) }.prefix(6)
        return VStack(spacing: 0) {
            ForEach(Array(hits)) { w in
                Button {
                    have.append(w.key)
                    typed = ""
                } label: {
                    HStack { Text("\(w.emoji)  \(w.name)"); Spacer(); Image(systemName: "plus") }
                        .padding(.horizontal, 16).frame(minHeight: 48)
                }
                .buttonStyle(.plain)
            }
        }
        .background(RoundedRectangle(cornerRadius: 16, style: .continuous).fill(Color(.secondarySystemGroupedBackground)))
    }

    private var chips: some View {
        FlowLayout(spacing: 8) {
            ForEach(have, id: \.self) { k in
                Button {
                    withAnimation { have.removeAll { $0 == k } }
                } label: {
                    HStack(spacing: 6) {
                        Text("\(byKey[k]?.emoji ?? "") \(byKey[k]?.name ?? k)")
                        Image(systemName: "xmark").font(.caption2.weight(.bold)).foregroundStyle(.secondary)
                    }
                    .padding(.horizontal, 14).padding(.vertical, 10)
                    .background(Capsule().fill(Color(.secondarySystemGroupedBackground)))
                }
                .buttonStyle(.plain)
                .accessibilityLabel("\(byKey[k]?.name ?? k), прибрати")
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var settings: some View {
        VStack(spacing: 0) {
            Stepper(value: $minutes, in: 15...180, step: 15) {
                HStack { Text("Час"); Spacer(); Text("до \(minutes) хв").foregroundStyle(.secondary).monospacedDigit() }
            }
            .padding(.horizontal, 16).frame(minHeight: 54)
            Divider().padding(.leading, 16)
            Stepper(value: $people, in: 1...12) {
                HStack { Text("Скільки людей"); Spacer(); Text("\(people)").foregroundStyle(.secondary).monospacedDigit() }
            }
            .padding(.horizontal, 16).frame(minHeight: 54)
        }
        .background(RoundedRectangle(cornerRadius: 20, style: .continuous).fill(Color(.secondarySystemGroupedBackground)))
    }

    private func add(_ text: String) async {
        let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty else { return }
        guard let r: ParseResult = try? await API.get("/api/v1/today/parse", query: [URLQueryItem(name: "text", value: t)]) else {
            hint = "Не вдалося розібрати — перевірте інтернет"
            return
        }
        let fresh = r.keys.filter { !have.contains($0) }
        withAnimation { have.append(contentsOf: fresh) }
        others = r.others
        if !fresh.isEmpty {
            hint = "Додали: \(fresh.count)" + (r.others.isEmpty ? "" : " · «\(r.others.joined(separator: "», «"))» немає в рецептах")
        } else {
            hint = r.others.isEmpty ? "Не знайшли продуктів у фразі" : "«\(r.others.joined(separator: "», «"))» немає в наших рецептах"
        }
    }

    private func show() {
        var q = "have=\(have.joined(separator: ","))&t=\(minutes)&n=\(people)"
        if let kit = info?.kit { q += "&k=\(kit.joined(separator: ","))" }
        open(.deck(Config.url("/today/dishes?" + q)))
    }
}

/// Чипи в рядки з перенесенням (як теги).
struct FlowLayout: Layout {
    var spacing: CGFloat = 8

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let width = proposal.width ?? .infinity
        var x: CGFloat = 0, y: CGFloat = 0, row: CGFloat = 0, maxX: CGFloat = 0
        for s in subviews {
            let size = s.sizeThatFits(.unspecified)
            if x > 0, x + size.width > width { x = 0; y += row + spacing; row = 0 }
            x += size.width + spacing
            row = max(row, size.height)
            maxX = max(maxX, x - spacing)
        }
        return CGSize(width: min(maxX, width), height: y + row)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        var x = bounds.minX, y = bounds.minY, row: CGFloat = 0
        for s in subviews {
            let size = s.sizeThatFits(.unspecified)
            if x > bounds.minX, x + size.width > bounds.maxX { x = bounds.minX; y += row + spacing; row = 0 }
            s.place(at: CGPoint(x: x, y: y), proposal: ProposedViewSize(size))
            x += size.width + spacing
            row = max(row, size.height)
        }
    }
}
