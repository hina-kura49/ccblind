import AppKit
import Observation
import ServiceManagement

/// Everything the menu shows, refreshed from the files once a second.
@Observable
@MainActor
final class Store {
    private(set) var events: [PushEvent] = []  // newest first, at most 20
    private(set) var requests: [PushRequest] = []  // pushes waiting for an answer
    private(set) var state: [String: Any] = [:]
    private(set) var scanning: String?  // repo being scanned
    var openAtLogin: Bool = SMAppService.mainApp.status == .enabled

    @ObservationIgnored private var timer: Timer?
    @ObservationIgnored private var eventsMtime: Date?
    @ObservationIgnored private var stateMtime: Date?
    @ObservationIgnored let panels = Panels()
    @ObservationIgnored private var scannedRepos: [String] {
        get { UserDefaults.standard.stringArray(forKey: "scannedRepos") ?? [] }
        set { UserDefaults.standard.set(Array(newValue.prefix(10)), forKey: "scannedRepos") }
    }

    init() {
        tick()
        let t = Timer(timeInterval: 1, repeats: true) { [weak self] _ in
            MainActor.assumeIsolated { self?.tick() }
        }
        RunLoop.main.add(t, forMode: .common)
        timer = t
    }

    // MARK: - reading the files

    func tick() {
        touchAlive()
        loadState()
        loadEvents()
        loadRequests()
    }

    private func touchAlive() {
        let fm = FileManager.default
        try? fm.createDirectory(at: Paths.data, withIntermediateDirectories: true)
        if fm.fileExists(atPath: Paths.alive.path) {
            try? fm.setAttributes([.modificationDate: Date()], ofItemAtPath: Paths.alive.path)
        } else {
            fm.createFile(atPath: Paths.alive.path, contents: Data())
        }
    }

    private func loadState() {
        let m = Paths.mtime(Paths.state)
        guard m != stateMtime else { return }
        stateMtime = m
        if let data = try? Data(contentsOf: Paths.state),
            let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
        {
            state = obj
        } else {
            state = [:]
        }
    }

    private func loadEvents() {
        let m = Paths.mtime(Paths.events)
        guard m != eventsMtime else { return }
        eventsMtime = m
        guard let text = try? String(contentsOf: Paths.events, encoding: .utf8) else {
            events = []
            return
        }
        let dec = JSONDecoder()
        events = text.split(separator: "\n").suffix(20).reversed().compactMap {
            try? dec.decode(PushEvent.self, from: Data($0.utf8))
        }
    }

    private func loadRequests() {
        let fm = FileManager.default
        let now = Date().timeIntervalSince1970
        let files = (try? fm.contentsOfDirectory(at: Paths.requests, includingPropertiesForKeys: nil)) ?? []
        var open: [PushRequest] = []
        for url in files where url.pathExtension == "answer" {
            let req = url.deletingPathExtension().appendingPathExtension("json")
            if !fm.fileExists(atPath: req.path), let m = Paths.mtime(url), m.timeIntervalSinceNow < -60 {
                try? fm.removeItem(at: url)  // the hook stopped waiting before the answer arrived
            }
        }
        for url in files where url.pathExtension == "json" {
            guard let data = try? Data(contentsOf: url),
                let req = try? JSONDecoder().decode(PushRequest.self, from: data)
            else { continue }
            if req.expires < now - 60 {
                try? fm.removeItem(at: url)  // left behind by a killed hook
                continue
            }
            let answered = fm.fileExists(atPath: url.deletingPathExtension().appendingPathExtension("answer").path)
            if req.expires > now && !answered { open.append(req) }
        }
        requests = open.sorted { $0.expires < $1.expires }
        panels.sync(requests: requests, store: self)
    }

    // MARK: - what the menu shows

    var watchingAll: Bool { !(state["disabled"] as? Bool ?? false) }

    var disabledRepos: Set<String> {
        Set((state["disabled_repos"] as? [String] ?? []).map(Paths.normalized))
    }

    func isWatched(_ repo: String) -> Bool { !disabledRepos.contains(Paths.normalized(repo)) }

    /// Repositories seen in pushes or scanned by hand, newest first.
    var recentRepos: [String] {
        var seen = Set<String>()
        var out: [String] = []
        for r in events.map(\.repo) + scannedRepos + Array(disabledRepos) where seen.insert(r).inserted {
            out.append(r)
        }
        return Array(out.prefix(12))
    }

    var iconName: String {
        if !requests.isEmpty { return "eye.trianglebadge.exclamationmark" }
        if !watchingAll { return "eye" }
        if let last = events.first, last.findings.contains(where: { $0.severity == "warn" }) {
            return "eye.slash.circle.fill"
        }
        return "eye.slash"
    }

    // MARK: - actions

    func answer(_ req: PushRequest, _ decision: String) {
        let url = Paths.requests.appendingPathComponent("\(req.id).answer")
        if let data = try? JSONSerialization.data(withJSONObject: ["decision": decision]) {
            try? Paths.writeAtomically(data, to: url)
        }
        loadRequests()
    }

    private func saveState(_ change: (inout [String: Any]) -> Void) {
        var s = state
        change(&s)
        if let data = try? JSONSerialization.data(withJSONObject: s, options: [.prettyPrinted, .sortedKeys]) {
            try? Paths.writeAtomically(data, to: Paths.state)
        }
        stateMtime = nil
        loadState()
    }

    func setWatchingAll(_ on: Bool) {
        saveState { $0["disabled"] = !on }
    }

    func setWatched(_ repo: String, _ on: Bool) {
        let r = Paths.normalized(repo)
        saveState { s in
            var list = (s["disabled_repos"] as? [String] ?? []).filter { Paths.normalized($0) != r }
            if !on { list.append(r) }
            s["disabled_repos"] = list
        }
    }

    func openInFinder(_ repo: String) {
        NSWorkspace.shared.open(URL(fileURLWithPath: repo))
    }

    func openInTerminal(_ repo: String) {
        guard let app = NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.apple.Terminal") else { return }
        NSWorkspace.shared.open(
            [URL(fileURLWithPath: repo)], withApplicationAt: app, configuration: NSWorkspace.OpenConfiguration())
    }

    func ignore(_ ruleID: String, in repo: String) {
        CCBlind.run(["ignore", ruleID], in: repo, state: state) { result in
            if case .failure(let msg) = result { Self.showError("Could not ignore \(ruleID)", msg) }
        }
    }

    func chooseAndScan() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.prompt = "Scan"
        panel.message = "Choose a git repository to scan for AI signatures in unpushed commits"
        NSApp.activate(ignoringOtherApps: true)
        if panel.runModal() == .OK, let url = panel.url { scan(url.path) }
    }

    func scan(_ repo: String) {
        scannedRepos = [repo] + scannedRepos.filter { $0 != repo }
        scanning = repo
        CCBlind.run(["--json"], in: repo, state: state) { [weak self] result in
            guard let self else { return }
            self.scanning = nil
            switch result {
            case .failure(let msg):
                Self.showError("Could not scan \((repo as NSString).lastPathComponent)", msg)
            case .success(let out):
                let findings = (try? JSONDecoder().decode([Finding].self, from: Data(out.utf8))) ?? []
                self.panels.showScan(repo: repo, findings: findings, store: self)
            }
        }
    }

    func setOpenAtLogin(_ on: Bool) {
        do {
            if on { try SMAppService.mainApp.register() } else { try SMAppService.mainApp.unregister() }
        } catch {
            Self.showError("Could not change Open at Login", error.localizedDescription)
        }
        openAtLogin = SMAppService.mainApp.status == .enabled
    }

    static func showError(_ title: String, _ message: String) {
        let alert = NSAlert()
        alert.messageText = title
        alert.informativeText = message
        NSApp.activate(ignoringOtherApps: true)
        alert.runModal()
    }
}

/// Running the ccblind command line in a repository.
enum CCBlind {
    enum Result { case success(String), failure(String) }

    /// How to call ccblind: the command `ccblind install --global` saved, or a ccblind on a usual path.
    static func command(state: [String: Any]) -> [String]? {
        if let cmd = state["command"] as? [String], let exe = cmd.first,
            FileManager.default.isExecutableFile(atPath: exe)
        {
            return cmd
        }
        let home = Paths.home.path
        for p in ["\(home)/.local/bin/ccblind", "/opt/homebrew/bin/ccblind", "/usr/local/bin/ccblind"]
        where FileManager.default.isExecutableFile(atPath: p) {
            return [p]
        }
        return nil
    }

    @MainActor static func run(
        _ args: [String], in repo: String, state: [String: Any],
        completion: @escaping @MainActor (Result) -> Void
    ) {
        guard let cmd = command(state: state) else {
            completion(.failure("ccblind was not found. Install it with pipx and run `ccblind install --global`."))
            return
        }
        DispatchQueue.global().async {
            let p = Process()
            p.executableURL = URL(fileURLWithPath: cmd[0])
            p.arguments = Array(cmd.dropFirst()) + args
            p.currentDirectoryURL = URL(fileURLWithPath: repo)
            var env = ProcessInfo.processInfo.environment
            env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:" + (env["PATH"] ?? "")
            p.environment = env
            let out = Pipe()
            let err = Pipe()
            p.standardOutput = out
            p.standardError = err
            var result: Result
            do {
                try p.run()
                let o = out.fileHandleForReading.readDataToEndOfFile()
                let e = err.fileHandleForReading.readDataToEndOfFile()
                p.waitUntilExit()
                let stdout = String(decoding: o, as: UTF8.self)
                let stderr = String(decoding: e, as: UTF8.self)
                result = p.terminationStatus == 0 ? .success(stdout) : .failure(stderr.isEmpty ? stdout : stderr)
            } catch {
                result = .failure(error.localizedDescription)
            }
            let r = result
            DispatchQueue.main.async { MainActor.assumeIsolated { completion(r) } }
        }
    }
}
