import Foundation

/// 取り込みスクリプトが debug/progress.json に書く進み具合。
public struct ImportProgress: Equatable {
    public var running: Bool
    public var total: Int
    public var done: Int
    public var stage: String?
    public var remainingMinutes: Int?
    public var updatedAt: Date

    /// 処理が落ちて running のまま残ったファイルを、取り込み中と見なさない時間。
    public static let staleAfter: TimeInterval = 60 * 60

    public static func parse(_ data: Data, now: Date = Date()) -> ImportProgress? {
        guard let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let state = object["state"] as? String,
              let total = object["total"] as? Int,
              let done = object["done"] as? Int,
              let updatedText = object["updated_at"] as? String,
              let updatedAt = timestampFormatter.date(from: updatedText) else {
            return nil
        }
        let fresh = now.timeIntervalSince(updatedAt) < staleAfter
        return ImportProgress(
            running: state == "running" && fresh,
            total: total,
            done: done,
            stage: object["stage"] as? String,
            remainingMinutes: object["remaining_minutes"] as? Int,
            updatedAt: updatedAt
        )
    }

    /// 「12/29 本目（文字起こし）・残り約40分」の形。
    public var summary: String {
        guard running else { return "取り込みは終わっています" }
        if done >= total {
            return "\(total)本を処理し、\(stage ?? "日次メモ")を作っています"
        }
        var text = "\(done + 1)/\(total) 本目"
        if let stage { text += "（\(stage)）" }
        if let remainingMinutes { text += "・残り約\(remainingMinutes)分" }
        return text
    }

    public var fraction: Double {
        total > 0 ? min(Double(done) / Double(total), 1) : 0
    }

    private static let timestampFormatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "yyyy-MM-dd'T'HH:mm:ss"
        return formatter
    }()
}
