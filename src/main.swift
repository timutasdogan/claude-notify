// ClaudeNotify - a minimal notification sender with a working click action.
//
// Built because terminal-notifier is dead on macOS 26 (it is a 2017 binary on
// NSUserNotification, deprecated in 10.14 and no longer delivered on Tahoe; it
// exits 0 and silently drops the notification, and never registers in
// com.apple.ncprefs). This uses UNUserNotificationCenter, the current API.
//
// Two modes:
//   post   -> args present: schedule a notification, exit.
//   click  -> no args: macOS relaunched us because you clicked a banner.
//             The response carries the focus payload; we run focus.py and exit.
//
// Usage:
//   ClaudeNotify --title T --subtitle S --message M --group G --sound Pop \
//                --kind terminal --tty /dev/ttys016 --cwd /path/to/project

import Cocoa
import UserNotifications

func parseArgs() -> [String: String] {
    var out: [String: String] = [:]
    let a = Array(CommandLine.arguments.dropFirst())
    var i = 0
    while i < a.count {
        let key = a[i]
        guard key.hasPrefix("--") else { i += 1; continue }
        let name = String(key.dropFirst(2))
        if i + 1 < a.count, !a[i + 1].hasPrefix("--") {
            out[name] = a[i + 1]
            i += 2
        } else {
            out[name] = "1"
            i += 1
        }
    }
    return out
}

final class Notifier: NSObject, NSApplicationDelegate, UNUserNotificationCenterDelegate {

    let args = parseArgs()
    var isPost: Bool { args["message"] != nil || args["title"] != nil }

    func applicationDidFinishLaunching(_ note: Notification) {
        let center = UNUserNotificationCenter.current()
        center.delegate = self

        if args["status"] != nil {
            center.getNotificationSettings { s in
                let auth: String
                switch s.authorizationStatus {
                case .notDetermined: auth = "notDetermined"
                case .denied:        auth = "denied"
                case .authorized:    auth = "authorized"
                case .provisional:   auth = "provisional"
                case .ephemeral:     auth = "ephemeral"
                @unknown default:    auth = "unknown"
                }
                let line = "auth=\(auth) alert=\(s.alertSetting.rawValue) sound=\(s.soundSetting.rawValue) center=\(s.notificationCenterSetting.rawValue)\n"
                FileHandle.standardOutput.write(line.data(using: .utf8)!)
                // also to disk: when launched via `open`, stdout goes nowhere
                try? line.write(toFile: "/tmp/ccnotify-status.txt", atomically: true, encoding: .utf8)
                exit(0)
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 5) { exit(9) }
            return
        }

        if isPost {
            center.requestAuthorization(options: [.alert, .sound]) { granted, err in
                if self.args["debug"] != nil {
                    let line = "granted=\(granted) err=\(String(describing: err)) bundle=\(Bundle.main.bundleIdentifier ?? "nil") path=\(Bundle.main.bundlePath)\n"
                    FileHandle.standardError.write(line.data(using: .utf8)!)
                    try? line.write(toFile: "/tmp/ccnotify-debug.txt", atomically: true, encoding: .utf8)
                }
                if granted {
                    self.send(center)
                } else {
                    // Not authorized yet. Fall back so the turn is never silent.
                    self.fallbackBanner()
                    exit(4)
                }
            }
            // never hang a hook
            DispatchQueue.main.asyncAfter(deadline: .now() + 10) { exit(0) }
        } else {
            // click relaunch: the delegate callback should arrive within a beat
            DispatchQueue.main.asyncAfter(deadline: .now() + 8) { exit(0) }
        }
    }

    func send(_ center: UNUserNotificationCenter) {
        let content = UNMutableNotificationContent()
        content.title = args["title"] ?? "Claude Code"
        if let s = args["subtitle"], !s.isEmpty { content.subtitle = s }
        content.body = args["message"] ?? ""

        if let snd = args["sound"], !snd.isEmpty, snd != "none" {
            content.sound = (snd == "default")
                ? .default
                : UNNotificationSound(named: UNNotificationSoundName(snd))
        }

        content.userInfo = [
            "kind": args["kind"] ?? "",
            "tty": args["tty"] ?? "",
            "cwd": args["cwd"] ?? "",
        ]

        // Same identifier replaces the previous banner for this session, so a
        // long-running session keeps one current notification instead of a pile.
        let group = args["group"] ?? "claude-code"
        content.threadIdentifier = group

        let request = UNNotificationRequest(identifier: group, content: content, trigger: nil)
        center.add(request) { err in
            if err != nil { self.fallbackBanner() }
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) { exit(err == nil ? 0 : 3) }
        }
    }

    /// Last resort so a finished turn is never silent: the old Script Editor path.
    func fallbackBanner() {
        let title = (args["title"] ?? "Claude Code").replacingOccurrences(of: "\"", with: "'")
        let body = (args["message"] ?? "done").replacingOccurrences(of: "\"", with: "'")
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
        p.arguments = ["-e", "display notification \"\(body)\" with title \"\(title)\" sound name \"Pop\""]
        try? p.run()
        p.waitUntilExit()
    }

    // Show the banner even though we are an accessory app.
    func userNotificationCenter(_ center: UNUserNotificationCenter,
                                willPresent notification: UNNotification,
                                withCompletionHandler handler: @escaping (UNNotificationPresentationOptions) -> Void) {
        handler([.banner, .sound, .list])
    }

    // The click.
    func userNotificationCenter(_ center: UNUserNotificationCenter,
                                didReceive response: UNNotificationResponse,
                                withCompletionHandler handler: @escaping () -> Void) {
        let info = response.notification.request.content.userInfo
        let kind = info["kind"] as? String ?? ""
        let tty = info["tty"] as? String ?? ""
        let cwd = info["cwd"] as? String ?? ""

        let focus = NSHomeDirectory() + "/.claude/automations/session-notify/focus.py"
        if FileManager.default.fileExists(atPath: focus) {
            let p = Process()
            p.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
            p.arguments = [focus, kind, tty, cwd]
            try? p.run()
            p.waitUntilExit()
        }
        handler()
        exit(0)
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let delegate = Notifier()
app.delegate = delegate
app.run()
