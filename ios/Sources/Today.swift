import SwiftUI
import Speech
import AVFoundation
import PhotosUI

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
    let csrf: String?
    let guest: Bool?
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

    /// Градієнт мікрофона й камери з макету: від світло-персикового до теракотового.
    private var warm: LinearGradient {
        LinearGradient(colors: [Color(red: 1.0, green: 0.867, blue: 0.6), Color(red: 0.85, green: 0.47, blue: 0.33)],
                       startPoint: .topLeading, endPoint: .bottomTrailing)
    }
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var pulse = false
    @State private var camera = false
    @State private var photo: PhotosPickerItem?
    @State private var scanning = false

    var body: some View {
        VStack(spacing: 0) {
            ScrollView {
                VStack(spacing: 14) {
                    Text("ЩО Є ВДОМА?").font(.system(size: 36, weight: .thin)).padding(.top, 12)
                    Text(dictation.listening ? (dictation.text.isEmpty ? "Слухаю…" : dictation.text)
                         : "тисни кнопку і перелічи все, що бачиш в холодильнику")
                        .font(.system(size: 16))
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                        .frame(minHeight: 40)
                    mic.padding(.vertical, 30)
                    if let p = dictation.problem { Text(p).font(.footnote).foregroundStyle(.orange).multilineTextAlignment(.center) }
                    chips
                    if scanning { ProgressView("Розпізнаємо фото…") }
                    if let hint { Text(hint).font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center) }
                }
                .padding(.horizontal, 24)
            }
            .scrollDismissesKeyboard(.interactively)
            VStack(spacing: 16) {
                if !typed.isEmpty { suggestions }
                HStack(spacing: 16) {
                    TextField("або напиши сюди", text: $typed)
                        .focused($typing)
                        .submitLabel(.done)
                        .onSubmit { Task { await add(typed); typed = "" } }
                        .multilineTextAlignment(.center)
                        .font(.system(size: 16))
                        .padding(.bottom, 4)
                        .overlay(alignment: .bottom) { Rectangle().fill(Color.secondary.opacity(0.5)).frame(height: 1) }
                    Menu {
                        Button { camera = true } label: { Label("Сфотографувати холодильник", systemImage: "camera") }
                        PhotosPicker(selection: $photo, matching: .images) { Label("Вибрати з галереї", systemImage: "photo") }
                    } label: {
                        Image(systemName: "camera").font(.system(size: 22, weight: .light)).foregroundStyle(warm)
                            .frame(width: 44, height: 44)
                    }
                    .accessibilityLabel("Фото холодильника")
                }
                Button(action: show) {
                    Text(have.isEmpty ? "ПОКАЗАТИ СТРАВИ" : "ПОКАЗАТИ СТРАВИ · \(have.count)")
                        .font(.system(size: 20, weight: .semibold)).frame(maxWidth: .infinity, minHeight: 48)
                }
                .buttonStyle(CapsuleStyle())
            }
            .padding(.horizontal, 24)
            .padding(.bottom, 12)
        }
        .background(Theme.bg.ignoresSafeArea())
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Menu {
                    Picker("Час", selection: $minutes) {
                        ForEach([15, 30, 45, 60, 90, 120, 180], id: \.self) { Text("до \($0) хв").tag($0) }
                    }
                    Picker("Скільки людей", selection: $people) {
                        ForEach(1...12, id: \.self) { Text("\($0) \(plural($0, "людина", "людини", "людей"))").tag($0) }
                    }
                } label: { Image(systemName: "slider.horizontal.3") }
                .accessibilityLabel("Час і скільки людей")
            }
        }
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
            pulse = now && !reduceMotion
        }
        .onChange(of: photo) { _, item in
            guard let item else { return }
            Task {
                if let d = try? await item.loadTransferable(type: Data.self), let jpeg = UIImage(data: d)?.jpegData(compressionQuality: 0.7) { await scan(jpeg) }
                photo = nil
            }
        }
        .fullScreenCover(isPresented: $camera) {
            CameraPicker { img in
                camera = false
                if let jpeg = img?.jpegData(compressionQuality: 0.7) { Task { await scan(jpeg) } }
            }
            .ignoresSafeArea()
        }
    }

    /// Мікрофон за макетом: коло 180 pt з кільцем-градієнтом і тонким мікрофоном; слухає — кільце дихає.
    private var mic: some View {
        Button {
            if dictation.listening { dictation.stop() } else { Task { await dictation.start() } }
        } label: {
            ZStack {
                if dictation.listening {
                    Circle().fill(warm).opacity(0.14)
                    Circle().stroke(warm, lineWidth: 2).opacity(pulse ? 0 : 0.6).scaleEffect(pulse ? 1.25 : 1)
                        .animation(reduceMotion ? nil : .easeOut(duration: 1.3).repeatForever(autoreverses: false), value: pulse)
                }
                Circle().strokeBorder(warm, lineWidth: 5)
                Image(systemName: dictation.listening ? "waveform" : "mic")
                    .font(.system(size: 76, weight: .ultraLight))
                    .foregroundStyle(warm)
                    .symbolEffect(.variableColor.iterative, isActive: dictation.listening && !reduceMotion)
            }
            .frame(width: 180, height: 180)
            .contentShape(Circle())
        }
        .buttonStyle(PressStyle())
        .sensoryFeedback(.impact(weight: .medium), trigger: dictation.listening)
        .accessibilityLabel(dictation.listening ? "Зупинити" : "Говорити")
        .accessibilityHint("Перелічіть продукти, які бачите в холодильнику")
    }

    private func scan(_ jpeg: Data) async {
        guard let i = info, i.guest != true, let csrf = i.csrf, !csrf.isEmpty else { open(.register); return }
        scanning = true
        defer { scanning = false }
        do {
            let r: ScanResult = try await API.upload("/fridge/scan", form: ["csrf": csrf, "kind": "fridge"], file: jpeg)
            let keys = r.items.map(\.ingredient).filter { $0 != "other" && !have.contains($0) }
            withAnimation { have.append(contentsOf: keys) }
            hint = keys.isEmpty ? "На фото продуктів не знайшли" : "З фото додали: \(keys.count)"
        } catch let m as APIMessage {
            hint = m.error
        } catch {
            hint = "Не вдалося розпізнати фото. Спробуйте ще раз або напишіть продукти."
        }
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

    /// Продукти — темні пігулки з ✕, по центру (як у макеті).
    private var chips: some View {
        FlowLayout(spacing: 8) {
            ForEach(have, id: \.self) { k in
                Button {
                    withAnimation { have.removeAll { $0 == k } }
                } label: {
                    HStack(spacing: 12) {
                        Text((byKey[k]?.name ?? k).lowercased()).font(.system(size: 14))
                        Image(systemName: "xmark").font(.system(size: 11, weight: .semibold))
                    }
                    .padding(.horizontal, 12).frame(height: 36)
                    .background(Capsule().fill(Color(.secondarySystemFill)))
                    .foregroundStyle(.primary)
                }
                .buttonStyle(.plain)
                .accessibilityLabel("\(byKey[k]?.name ?? k), прибрати")
            }
        }
        .frame(maxWidth: .infinity)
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
