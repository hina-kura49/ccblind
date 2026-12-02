import SwiftUI

@main
struct CCBlindBarApp: App {
    @State private var store = Store()

    var body: some Scene {
        MenuBarExtra {
            MenuContent(store: store)
        } label: {
            Image(systemName: store.iconName)
        }
        .menuBarExtraStyle(.menu)
    }
}

struct MenuContent: View {
    @Bindable var store: Store

    var body: some View {
        if !store.requests.isEmpty {
            Button("Answer \(store.requests.count) paused push\(store.requests.count == 1 ? "" : "es")…") {
                store.panels.showAll()
            }
            Divider()
        }

        Section("Recent pushes") {
            if store.events.isEmpty {
                Text("No pushes yet")
            }
            ForEach(store.events) { EventMenu(event: $0, store: store) }
        }

        Divider()

        Toggle(
            "Watch every push",
            isOn: Binding(get: { store.watchingAll }, set: { store.setWatchingAll($0) }))
        Menu("Watch repositories") {
            if store.recentRepos.isEmpty { Text("Repositories appear here after a push") }
            ForEach(store.recentRepos, id: \.self) { repo in
                Toggle(
                    (repo as NSString).lastPathComponent,
                    isOn: Binding(get: { store.isWatched(repo) }, set: { store.setWatched(repo, $0) }))
            }
        }
        .disabled(!store.watchingAll)

        Menu(store.scanning == nil ? "Scan now" : "Scanning…") {
            Button("Choose folder…") { store.chooseAndScan() }
            if !store.recentRepos.isEmpty { Divider() }
            ForEach(store.recentRepos, id: \.self) { repo in
                Button((repo as NSString).lastPathComponent) { store.scan(repo) }
            }
        }
        .disabled(store.scanning != nil)

        Divider()

        Toggle("Open at Login", isOn: Binding(get: { store.openAtLogin }, set: { store.setOpenAtLogin($0) }))
        Button("Quit ccblind") { NSApp.terminate(nil) }.keyboardShortcut("q")
    }
}

struct EventMenu: View {
    let event: PushEvent
    let store: Store

    private var title: String {
        var parts = [event.repoName]
        if let b = event.branch, !b.isEmpty { parts.append(b) }
        if let d = event.date { parts.append(Self.format(d)) }
        let n = event.findings.count
        parts.append(n == 0 ? "clean" : "\(n) finding\(n == 1 ? "" : "s")")
        return parts.joined(separator: " · ")
    }

    var body: some View {
        Menu {
            Button("Open in Finder") { store.openInFinder(event.repo) }
            Button("Open in Terminal") { store.openInTerminal(event.repo) }
            Divider()
            Text(event.outcome.prefix(1).uppercased() + event.outcome.dropFirst()
                + (event.remote.map { " · \($0)" } ?? ""))
            ForEach(event.findings) { f in
                Menu("\(f.rule_id)  \(f.matched)") {
                    Text("\(f.where) · \(f.field) · \(f.confidence)")
                    Button("Ignore this rule in this repo") { store.ignore(f.rule_id, in: event.repo) }
                }
            }
        } label: {
            Label(title, systemImage: event.symbol)
        }
    }

    static func format(_ d: Date) -> String {
        let f = DateFormatter()
        f.dateFormat = Calendar.current.isDateInToday(d) ? "HH:mm" : "M/d HH:mm"
        return f.string(from: d)
    }
}
