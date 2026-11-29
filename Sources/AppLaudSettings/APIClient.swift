import Foundation
import AppLaudSettingsKit

struct APIClient {
    func testConnection(baseURL: String, model: String, apiKey: String?) async throws {
        let endpoint = try APIEndpoint.validate(baseURL).appendingPathComponent("chat/completions")
        var request = URLRequest(url: endpoint)
        request.httpMethod = "POST"
        request.timeoutInterval = 30
        request.cachePolicy = .reloadIgnoringLocalCacheData
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        if let apiKey, !apiKey.isEmpty {
            request.setValue("Bearer " + apiKey, forHTTPHeaderField: "Authorization")
        }
        let payload: [String: Any] = [
            "model": model,
            "messages": [["role": "user", "content": "接続確認です。OKとだけ返してください。"]],
            "temperature": 0,
            "stream": true,
            "max_tokens": 128
        ]
        request.httpBody = try JSONSerialization.data(withJSONObject: payload)
        let configuration = URLSessionConfiguration.ephemeral
        let session = URLSession(configuration: configuration)
        let (bytes, response) = try await session.bytes(for: request)
        guard let httpResponse = response as? HTTPURLResponse,
              (200..<300).contains(httpResponse.statusCode) else {
            throw APIConnectionError.network
        }
        var content = ""
        for try await line in bytes.lines {
            guard line.hasPrefix("data:") else { continue }
            let data = line.dropFirst("data:".count).trimmingCharacters(in: .whitespaces)
            if data == "[DONE]" { break }
            guard let eventData = data.data(using: .utf8),
                  let event = try JSONSerialization.jsonObject(with: eventData) as? [String: Any] else {
                continue
            }
            if event["error"] != nil {
                throw APIConnectionError.rejected
            }
            let choices = event["choices"] as? [[String: Any]] ?? []
            for choice in choices {
                let delta = choice["delta"] as? [String: Any]
                if let piece = delta?["content"] as? String {
                    content += piece
                }
            }
        }
        guard !content.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            throw APIConnectionError.emptyResponse
        }
    }
}

enum APIConnectionError: LocalizedError {
    case rejected
    case emptyResponse
    case network

    var errorDescription: String? {
        switch self {
        case .rejected:
            return "接続先がAPIリクエストを拒否しました。URL・モデル・キーを確認してください。"
        case .emptyResponse:
            return "接続できましたが、モデルから本文が返りませんでした。"
        case .network:
            return "APIに接続できませんでした。URLとネットワークを確認してください。"
        }
    }
}
