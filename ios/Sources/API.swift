import Foundation

/// Картка страви з GET /api/v1/deck (сервер рахує підбір, ціни й схожі страви — застосунок лише показує).
struct DeckCard: Decodable, Identifiable, Equatable {
    let id: String
    let title: String
    let emoji: String
    let minutes: Int
    let photo: String?
    let photoBlur: String?
    let photoGlow: String?
    let buyCount: Int
    let buyText: String
    let haveCount: Int
    let hint: String?
    let href: String
    let shareUrl: String
    let similar: [String]
}

struct DeckMeal: Decodable, Hashable, Identifiable {
    let id: String
    let title: String
}

struct DeckResponse: Decodable {
    let meal: String
    let meals: [DeckMeal]
    let badge: String?
    let csrf: String
    let guest: Bool
    let qs: String
    let cards: [DeckCard]
}

struct RecipeIngredient: Decodable, Hashable {
    let key: String
    let name: String
    let qty: String
    let emoji: String
}

struct RecipeRating: Decodable, Equatable {
    let avg: Double
    let count: Int
    let mine: Int
}

/// КБЖУ однієї порції (рахує сервер, menu.nutrition): ккал і грами білків, жирів, вуглеводів.
struct Nutrition: Decodable {
    let kcal: Int
    let p: Int
    let f: Int
    let c: Int
}

struct RecipeDetail: Decodable {
    let id: String
    let title: String
    let emoji: String
    let minutes: Int
    let kcal: Int?
    var nutrition: Nutrition? = nil
    var normShare: Int? = nil          // % денної норми людини в одній порції (якщо вказала свої дані)
    let people: Int
    let photo: String?
    let ingredients: [RecipeIngredient]
    let extras: [String]
    let steps: [String]
    var rating: RecipeRating?
    var liked: Bool
    let saved: Bool
    let shareUrl: String?
    let src: String?
    let csrf: String
    let guest: Bool
}

enum APIError: Error { case http(Int) }

/// Помилка з текстом від сервера («Сільпо» просить зачекати тощо).
struct APIMessage: Error, Decodable {
    let error: String
    let retry: Bool?
}

@MainActor
enum API {
    static let session: URLSession = {
        let c = URLSessionConfiguration.default
        c.httpCookieStorage = .shared
        c.httpShouldSetCookies = true
        c.urlCache = .shared
        c.timeoutIntervalForRequest = 60     // перший запит після паузи сервер «прокидається» (ціни «Сільпо»)
        return URLSession(configuration: c)
    }()

    static func deck(query: [URLQueryItem]) async throws -> DeckResponse {
        try await get("/api/v1/deck", query: query)
    }

    static func recipe(_ id: String, people: Int? = nil) async throws -> RecipeDetail {
        try await get("/api/v1/recipe/\(id)", query: people.map { [URLQueryItem(name: "n", value: String($0))] } ?? [])
    }

    static func get<T: Decodable>(_ path: String, query: [URLQueryItem]) async throws -> T {
        await Cookies.pull()
        var comps = URLComponents(url: Config.url(path), resolvingAgainstBaseURL: false)!
        if !query.isEmpty { comps.queryItems = query }
        var req = URLRequest(url: comps.url!)
        req.setValue("application/json", forHTTPHeaderField: "Accept")
        let (data, resp) = try await session.data(for: req)
        if let h = resp as? HTTPURLResponse, h.statusCode >= 400 { throw APIError.http(h.statusCode) }
        await Cookies.push()
        let dec = JSONDecoder()
        dec.keyDecodingStrategy = .convertFromSnakeCase
        return try dec.decode(T.self, from: data)
    }

    /// POST з відповіддю JSON (замовлення в «Сільпо»). Помилка сервера → APIMessage з текстом для людини.
    static func postJSON<T: Decodable>(_ path: String, _ form: [String: String]) async throws -> T {
        await Cookies.pull()
        var req = URLRequest(url: Config.url(path))
        req.httpMethod = "POST"
        req.timeoutInterval = 90
        req.setValue("application/x-www-form-urlencoded", forHTTPHeaderField: "Content-Type")
        req.setValue("application/json", forHTTPHeaderField: "Accept")
        req.httpBody = encode(form)
        let (data, resp) = try await session.data(for: req)
        await Cookies.push()
        let dec = JSONDecoder()
        dec.keyDecodingStrategy = .convertFromSnakeCase
        if let h = resp as? HTTPURLResponse, h.statusCode >= 400 {
            if let m = try? dec.decode(APIMessage.self, from: data) { throw m }
            throw APIError.http(h.statusCode)
        }
        return try dec.decode(T.self, from: data)
    }

    static func encode(_ form: [String: String]) -> Data? {
        let allowed = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "-._~"))
        return form.map { k, v in "\(k)=\(v.addingPercentEncoding(withAllowedCharacters: allowed) ?? "")" }
            .joined(separator: "&").data(using: .utf8)
    }

    /// Фото → сервер (multipart): розпізнавання холодильника чи чека. Фото сервер не зберігає.
    static func upload<T: Decodable>(_ path: String, form: [String: String], file: Data, field: String = "photo") async throws -> T {
        await Cookies.pull()
        let boundary = "koshyk-\(UUID().uuidString)"
        var body = Data()
        for (k, v) in form {
            body.append("--\(boundary)\r\nContent-Disposition: form-data; name=\"\(k)\"\r\n\r\n\(v)\r\n".data(using: .utf8)!)
        }
        body.append("--\(boundary)\r\nContent-Disposition: form-data; name=\"\(field)\"; filename=\"photo.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n".data(using: .utf8)!)
        body.append(file)
        body.append("\r\n--\(boundary)--\r\n".data(using: .utf8)!)
        var req = URLRequest(url: Config.url(path))
        req.httpMethod = "POST"
        req.timeoutInterval = 90
        req.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        req.httpBody = body
        let (data, resp) = try await session.data(for: req)
        let dec = JSONDecoder()
        dec.keyDecodingStrategy = .convertFromSnakeCase
        if let h = resp as? HTTPURLResponse, h.statusCode >= 400 {
            if let m = try? dec.decode(APIMessage.self, from: data) { throw m }
            throw APIError.http(h.statusCode)
        }
        return try dec.decode(T.self, from: data)
    }

    /// Форма з повторюваними полями (kitchen=oven&kitchen=stove) — як чекбокси на сайті.
    @discardableResult
    static func postPairs(_ path: String, _ form: [String: String], list: [(String, String)]) async -> Bool {
        await Cookies.pull()
        var req = URLRequest(url: Config.url(path))
        req.httpMethod = "POST"
        req.setValue("application/x-www-form-urlencoded", forHTTPHeaderField: "Content-Type")
        let allowed = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "-._~"))
        let pairs = form.map { ($0.key, $0.value) } + list
        req.httpBody = pairs.map { "\($0.0)=\($0.1.addingPercentEncoding(withAllowedCharacters: allowed) ?? "")" }
            .joined(separator: "&").data(using: .utf8)
        do {
            let (_, resp) = try await session.data(for: req)
            await Cookies.push()
            return ((resp as? HTTPURLResponse)?.statusCode ?? 500) < 400
        } catch {
            return false
        }
    }

    /// Ті самі дії, що й на сайті (форма + csrf із відповіді колоди). Помилки не зупиняють людину — лише в журнал.
    @discardableResult
    static func post(_ path: String, _ form: [String: String]) async -> Bool {
        await Cookies.pull()
        var req = URLRequest(url: Config.url(path))
        req.httpMethod = "POST"
        req.setValue("application/x-www-form-urlencoded", forHTTPHeaderField: "Content-Type")
        let allowed = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "-._~"))
        req.httpBody = form.map { k, v in
            "\(k)=\(v.addingPercentEncoding(withAllowedCharacters: allowed) ?? "")"
        }.joined(separator: "&").data(using: .utf8)
        do {
            let (_, resp) = try await session.data(for: req)
            await Cookies.push()
            return ((resp as? HTTPURLResponse)?.statusCode ?? 500) < 400
        } catch {
            print("Кошик: \(path) не вдалося: \(error)")
            return false
        }
    }
}
