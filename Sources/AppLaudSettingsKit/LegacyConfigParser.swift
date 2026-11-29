import Foundation

public enum LegacyConfigParser {
    public static func values(at url: URL) throws -> [String: String] {
        let text = try String(contentsOf: url, encoding: .utf8)
        var result: [String: String] = [:]
        for rawLine in text.split(whereSeparator: \.isNewline) {
            var line = String(rawLine).trimmingCharacters(in: .whitespaces)
            guard !line.isEmpty, !line.hasPrefix("#") else { continue }
            if line.hasPrefix("export ") {
                line.removeFirst("export ".count)
            }
            guard let equals = line.firstIndex(of: "=") else { continue }
            let key = String(line[..<equals]).trimmingCharacters(in: .whitespaces)
            let valueText = String(line[line.index(after: equals)...])
            guard let value = parseValue(valueText) else { continue }
            result[key] = value
        }
        return result
    }

    private static func parseValue(_ rawValue: String) -> String? {
        let trimmed = rawValue.trimmingCharacters(in: .whitespaces)
        guard let first = trimmed.first else { return "" }
        if first == "'" || first == "\"" {
            return parseQuoted(trimmed, quote: first)
        }
        let value = trimmed.prefix { character in
            !character.isWhitespace && character != "#"
        }
        guard !value.hasPrefix("(") else { return nil }
        return expandHome(String(value))
    }

    private static func parseQuoted(_ text: String, quote: Character) -> String? {
        var result = ""
        var escaped = false
        for character in text.dropFirst() {
            if escaped {
                result.append(character)
                escaped = false
                continue
            }
            if character == "\\" {
                escaped = true
                continue
            }
            if character == quote {
                return expandHome(result)
            }
            result.append(character)
        }
        return nil
    }

    private static func expandHome(_ value: String) -> String {
        value
            .replacingOccurrences(of: "${HOME}", with: NSHomeDirectory())
            .replacingOccurrences(of: "$HOME", with: NSHomeDirectory())
            .replacingOccurrences(of: "~", with: NSHomeDirectory(), options: .anchored)
    }
}

public struct LegacyLLMConfiguration {
    public let baseURL: String?
    public let model: String?
    public let apiKey: String?

    public init(url: URL) throws {
        let values = try LegacyConfigParser.values(at: url)
        baseURL = values["LLM_BASE_URL"]
        model = values["LLM_MODEL"]
        apiKey = values["LLM_API_KEY"]
    }
}
