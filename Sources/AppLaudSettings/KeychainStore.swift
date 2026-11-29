import Foundation
import Security
import AppLaudSettingsKit

final class KeychainStore: KeychainStoring {
    static let service = "local.applaud.llm"
    static let account = "default"

    private let service: String
    private let account: String

    init(service: String = KeychainStore.service, account: String = KeychainStore.account) {
        self.service = service
        self.account = account
    }

    func load() throws -> String? {
        var query = baseQuery
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var item: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &item)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess, let data = item as? Data,
              let value = String(data: data, encoding: .utf8) else {
            throw KeychainError.readFailed(status)
        }
        return value
    }

    func exists() throws -> Bool {
        var query = baseQuery
        query[kSecReturnAttributes as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var item: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &item)
        if status == errSecItemNotFound { return false }
        guard status == errSecSuccess else {
            throw KeychainError.readFailed(status)
        }
        return true
    }

    func save(_ value: String) throws {
        let access = try makeAccess()
        var query = baseQuery
        query[kSecValueData as String] = Data(value.utf8)
        query[kSecAttrAccess as String] = access
        let status = SecItemAdd(query as CFDictionary, nil)
        if status == errSecDuplicateItem {
            let deleteStatus = SecItemDelete(baseQuery as CFDictionary)
            guard deleteStatus == errSecSuccess else {
                throw KeychainError.writeFailed(deleteStatus)
            }
            let retryStatus = SecItemAdd(query as CFDictionary, nil)
            guard retryStatus == errSecSuccess else {
                throw KeychainError.writeFailed(retryStatus)
            }
            return
        }
        guard status == errSecSuccess else {
            throw KeychainError.writeFailed(status)
        }
    }

    func repairAccessControl() throws {
        guard let value = try load() else {
            throw KeychainError.readFailed(errSecItemNotFound)
        }
        let backup = KeychainStore(service: service + ".repair", account: account)
        try backup.save(value)
        try delete()
        try save(value)
        try backup.delete()
    }

    func delete() throws {
        let status = SecItemDelete(baseQuery as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else {
            throw KeychainError.deleteFailed(status)
        }
    }

    private var baseQuery: [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account
        ]
    }

    private func makeAccess() throws -> SecAccess {
        let executable = Bundle.main.executablePath ?? CommandLine.arguments[0]
        var applications: [SecTrustedApplication] = []
        for path in [executable, "/usr/bin/security"] {
            var application: SecTrustedApplication?
            let status = SecTrustedApplicationCreateFromPath(path, &application)
            guard status == errSecSuccess, let application else {
                throw KeychainError.writeFailed(status)
            }
            applications.append(application)
        }
        var access: SecAccess?
        let status = SecAccessCreate(
            "AppLaud API key" as CFString,
            applications as CFArray,
            &access
        )
        guard status == errSecSuccess, let access else {
            throw KeychainError.writeFailed(status)
        }
        return access
    }
}

enum KeychainError: LocalizedError {
    case readFailed(OSStatus)
    case writeFailed(OSStatus)
    case deleteFailed(OSStatus)

    var errorDescription: String? {
        switch self {
        case .readFailed:
            return "キーチェーンからAPIキーを読み取れませんでした。"
        case .writeFailed:
            return "キーチェーンへAPIキーを保存できませんでした。"
        case .deleteFailed:
            return "キーチェーンからAPIキーを削除できませんでした。"
        }
    }
}
