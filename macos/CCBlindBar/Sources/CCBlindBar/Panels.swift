import AppKit
import SwiftUI

/// Small floating panels in the top-right corner: one per paused push, plus scan results.
/// They float above other windows but don't steal focus or block anything.
@MainActor
final class Panels {
    private var requestPanels: [String: NSPanel] = [:]
    private var scanPanel: NSPanel?

    func sync(requests: [PushRequest], store: Store) {
        let ids = Set(requests.map(\.id))
        for (id, panel) in requestPanels where !ids.contains(id) {
            (panel as? ClosingPanel)?.onClose = nil
            panel.close()  // answered here, or the hook gave up / was stopped
            requestPanels[id] = nil
        }
        for req in requests where requestPanels[req.id] == nil {
            let view = RequestView(request: req) { [weak store] decision in store?.answer(req, decision) }
            let panel = makePanel(title: "ccblind", content: view) { [weak store] in store?.answer(req, "cancel") }
            requestPanels[req.id] = panel
            NSSound(named: "Funk")?.play()
        }
        layout()
    }

    /// Bring every waiting panel to the front again.
    func showAll() {
        for p in requestPanels.values { p.orderFrontRegardless() }
    }

    func showScan(repo: String, findings: [Finding], store: Store) {
        scanPanel?.close()
        var panel: NSPanel?
        let view = ScanView(
            repo: repo, findings: findings,
            onIgnore: { [weak store] rule in store?.ignore(rule, in: repo) },
            onClose: { panel?.close() })
        panel = makePanel(title: "ccblind scan", content: view, onClose: nil)
        scanPanel = panel
        layout()
    }

    private func makePanel<V: View>(title: String, content: V, onClose: (() -> Void)?) -> NSPanel {
        let panel = ClosingPanel(
            contentRect: NSRect(x: 0, y: 0, width: 380, height: 200),
            styleMask: [.titled, .closable, .nonactivatingPanel, .utilityWindow],
            backing: .buffered, defer: false)
        panel.title = title
        panel.level = .floating
        panel.isFloatingPanel = true
        panel.hidesOnDeactivate = false
        panel.isReleasedWhenClosed = false
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        panel.onClose = onClose
        let host = NSHostingView(rootView: content.frame(width: 380).fixedSize(horizontal: false, vertical: true))
        panel.contentView = host
        panel.setContentSize(host.fittingSize)
        panel.orderFrontRegardless()
        return panel
    }

    /// Stack the panels down from the top-right corner of the main screen.
    private func layout() {
        guard let screen = NSScreen.main?.visibleFrame else { return }
        var top = screen.maxY - 12
        let panels = requestPanels.values.sorted { $0.title < $1.title } + [scanPanel].compactMap { $0 }
        for p in panels where p.isVisible {
            let size = p.frame.size
            p.setFrameOrigin(NSPoint(x: screen.maxX - size.width - 12, y: top - size.height))
            top -= size.height + 8
        }
    }
}

/// A panel whose close button counts as "Cancel".
final class ClosingPanel: NSPanel {
    var onClose: (() -> Void)?
    override func close() {
        let cb = onClose
        onClose = nil
        super.close()
        cb?()
    }
}

struct RequestView: View {
    let request: PushRequest
    let answer: (String) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .firstTextBaseline) {
                Image(systemName: "eye.trianglebadge.exclamationmark").foregroundStyle(.orange)
                VStack(alignment: .leading, spacing: 2) {
                    Text("AI signatures in this push").font(.headline)
                    Text(
                        "\(request.repoName) → \(request.remote ?? "remote")"
                            + (request.branch.map { $0.isEmpty ? "" : " / \($0)" } ?? "")
                    )
                    .font(.subheadline).foregroundStyle(.secondary)
                }
            }
            FindingList(findings: request.findings)
            HStack {
                TimelineView(.periodic(from: .now, by: 1)) { ctx in
                    let left = max(0, Int(request.expires - ctx.date.timeIntervalSince1970))
                    Text("Cancels in \(left) s").font(.caption).foregroundStyle(.secondary).monospacedDigit()
                }
                Spacer()
                Button("Cancel") { answer("cancel") }.keyboardShortcut(.cancelAction)
                Button("Push anyway") { answer("push") }
            }
        }
        .padding(14)
    }
}

struct ScanView: View {
    let repo: String
    let findings: [Finding]
    let onIgnore: (String) -> Void
    let onClose: () -> Void
    @State private var ignored: Set<String> = []

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text((repo as NSString).lastPathComponent).font(.headline)
            if findings.isEmpty {
                Label("No AI signatures in unpushed commits", systemImage: "checkmark.circle")
            } else {
                ForEach(findings) { f in
                    HStack {
                        FindingRow(finding: f)
                        Spacer()
                        Button(ignored.contains(f.rule_id) ? "Ignored" : "Ignore here") {
                            ignored.insert(f.rule_id)
                            onIgnore(f.rule_id)
                        }
                        .disabled(ignored.contains(f.rule_id))
                        .help("Add \(f.rule_id) to .ccblind.toml in this repository")
                    }
                }
            }
            HStack {
                Spacer()
                Button("Close", action: onClose).keyboardShortcut(.cancelAction)
            }
        }
        .padding(14)
    }
}

struct FindingList: View {
    let findings: [Finding]
    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            ForEach(findings.prefix(8)) { FindingRow(finding: $0) }
            if findings.count > 8 {
                Text("and \(findings.count - 8) more").font(.caption).foregroundStyle(.secondary)
            }
        }
    }
}

struct FindingRow: View {
    let finding: Finding
    var body: some View {
        VStack(alignment: .leading, spacing: 1) {
            Text("\(finding.where)  \(finding.rule_id)").font(.system(.caption, design: .monospaced))
            Text(finding.matched).font(.caption).foregroundStyle(.secondary).lineLimit(1).truncationMode(.tail)
        }
    }
}
