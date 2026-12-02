import Foundation

/// The same files the Python side uses (see src/ccblind/watch.py).
enum Paths {
    static let home = FileManager.default.homeDirectoryForCurrentUser

    static var data: URL {
        if let env = ProcessInfo.processInfo.environment["CCBLIND_DATA_DIR"], !env.isEmpty {
            return URL(fileURLWithPath: env)
        }
        return home.appendingPathComponent("Library/Application Support/ccblind")
    }

    static var requests: URL { data.appendingPathComponent("requests") }
    static var events: URL { data.appendingPathComponent("events.jsonl") }
    static var alive: URL { data.appendingPathComponent("app.alive") }
    static var state: URL { home.appendingPathComponent(".config/ccblind/state.json") }

    static func mtime(_ url: URL) -> Date? {
        (try? FileManager.default.attributesOfItem(atPath: url.path))?[.modificationDate] as? Date
    }

    /// Write a file so a reader never sees half of it.
    static func writeAtomically(_ data: Data, to url: URL) throws {
        try FileManager.default.createDirectory(
            at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        try data.write(to: url, options: .atomic)
    }

    static func normalized(_ path: String) -> String {
        // same as Python's Path.resolve(): keeps /private/tmp, unlike resolvingSymlinksInPath
        guard let c = realpath(path, nil) else { return path }
        defer { free(c) }
        return String(cString: c)
    }
}
