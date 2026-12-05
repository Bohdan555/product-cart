import AuthenticationServices
import CryptoKit
import SwiftUI

/// «Увійти з Apple»: Apple дає підписаний токен, сервер перевіряє його (POST /api/v1/auth/apple) і ставить куку сесії.
/// nonce — випадковий рядок: Apple кладе в токен його SHA-256, сервер звіряє з «сирим» — чужий токен не підставити.
struct AppleSignInButton: View {
    var onDone: () -> Void = {}
    @Environment(\.colorScheme) private var scheme
    @State private var nonce = ""
    @State private var busy = false
    @State private var error: String?

    var body: some View {
        VStack(spacing: 6) {
            SignInWithAppleButton(.continue) { request in
                nonce = Self.randomNonce()
                request.requestedScopes = [.email]
                request.nonce = Self.sha256(nonce)
            } onCompletion: { result in
                Task { await finish(result) }
            }
            .signInWithAppleButtonStyle(scheme == .dark ? .white : .black)
            .frame(height: 50)
            .clipShape(Capsule())
            .disabled(busy)
            .overlay { if busy { ProgressView() } }
            if let error { Text(error).font(.footnote).foregroundStyle(.orange) }
        }
    }

    private func finish(_ result: Result<ASAuthorization, Error>) async {
        error = nil
        switch result {
        case .failure(let e):
            if (e as? ASAuthorizationError)?.code != .canceled { error = "Apple не підтвердила вхід. Спробуйте ще раз." }
        case .success(let auth):
            guard let cred = auth.credential as? ASAuthorizationAppleIDCredential,
                  let data = cred.identityToken, let token = String(data: data, encoding: .utf8) else {
                error = "Apple не підтвердила вхід. Спробуйте ще раз."
                return
            }
            busy = true
            defer { busy = false }
            do {
                let _: AppleLogin = try await API.postJSON("/api/v1/auth/apple", ["identity_token": token, "nonce": nonce])
                Native.haptic(.medium)
                NotificationCenter.default.post(name: .koshykAuth, object: nil)
                onDone()
            } catch let m as APIMessage {
                error = m.error
            } catch {
                self.error = "Немає зв'язку. Спробуйте ще раз."
            }
        }
    }

    private static func randomNonce() -> String {
        let chars = Array("0123456789ABCDEFGHIJKLMNOPQRSTUVXYZabcdefghijklmnopqrstuvwxyz-._")
        return String((0..<32).map { _ in chars[Int.random(in: 0..<chars.count)] })
    }

    private static func sha256(_ s: String) -> String {
        SHA256.hash(data: Data(s.utf8)).map { String(format: "%02x", $0) }.joined()
    }
}

struct AppleLogin: Decodable {
    let ok: Bool
    let new: Bool
}
