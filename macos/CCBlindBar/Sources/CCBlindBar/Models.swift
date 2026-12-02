import Foundation

/// One finding, as printed by `ccblind --json` and stored in events and requests.
struct Finding: Codable, Hashable, Identifiable {
    var rule_id: String
    var confidence: String
    var severity: String
    var `where`: String
    var field: String
    var matched: String

    var id: String { "\(rule_id)|\(`where`)|\(matched)" }
}

/// A line of events.jsonl: one checked push.
struct PushEvent: Codable, Identifiable {
    var repo: String
    var remote: String?
    var url: String?
    var branch: String?
    var time: String
    var findings: [Finding]
    var decision: String
    var via: String?

    var id: String { "\(time)|\(repo)|\(branch ?? "")|\(decision)" }
    var repoName: String { (repo as NSString).lastPathComponent }
    var date: Date? { ISO8601DateFormatter().date(from: time) }

    var symbol: String {
        switch decision {
        case "clean": return "checkmark.circle"
        case "info": return "info.circle"
        case "push": return "exclamationmark.triangle"
        default: return "xmark.octagon"  // cancel, timeout, blocked
        }
    }

    var outcome: String {
        switch decision {
        case "clean": return "clean"
        case "info": return "pushed (info only)"
        case "push": return "pushed anyway"
        case "cancel": return "cancelled"
        case "timeout": return "cancelled (no answer)"
        case "blocked": return "blocked"
        default: return decision
        }
    }
}

/// requests/<id>.json: a paused push waiting for an answer.
struct PushRequest: Codable, Identifiable {
    var id: String
    var repo: String
    var remote: String?
    var url: String?
    var branch: String?
    var time: String?
    var expires: Double
    var findings: [Finding]

    var repoName: String { (repo as NSString).lastPathComponent }
}
