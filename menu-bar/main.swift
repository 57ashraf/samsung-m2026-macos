// The printer icon in the menu bar. It only presses buttons that exist elsewhere: phone printing is
// phone-printing.sh (a copy is inside the app), the rest is lp, Print Center and macOS settings.
// So printing never depends on this app. Built and installed by menu-bar.sh.
import AppKit
import IOKit.ps
import IOKit.pwr_mgt
import IOUSBHost
import Network
import ServiceManagement

let printQueue = ProcessInfo.processInfo.environment["M2026_QUEUE"] ?? "Samsung_M2026"

/// Runs a program without blocking the menu. Returns whether it worked and what it said.
func run(_ program: String, _ arguments: [String]) async -> (worked: Bool, said: String) {
    await withCheckedContinuation { done in
        DispatchQueue.global().async {
            let process = Process(), pipe = Pipe()
            process.executableURL = URL(fileURLWithPath: program)
            process.arguments = arguments
            process.standardInput = FileHandle.nullDevice
            process.standardOutput = pipe
            process.standardError = pipe
            do { try process.run() } catch {
                done.resume(returning: (false, error.localizedDescription))
                return
            }
            let said = String(decoding: pipe.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
            process.waitUntilExit()
            done.resume(returning: (process.terminationStatus == 0,
                                    said.trimmingCharacters(in: .whitespacesAndNewlines)))
        }
    }
}

/// The printer, if it is plugged in and switched on. It calls itself "M2020 Series" over USB.
/// `kind` is IOUSBHostDevice, or IOUSBHostInterface for the part that can be talked to.
func findPrinter(_ kind: String) -> io_service_t? {
    var services = io_iterator_t()
    guard IOServiceGetMatchingServices(kIOMainPortDefault, IOServiceMatching(kind), &services) == KERN_SUCCESS
        else { return nil }
    defer { IOObjectRelease(services) }
    while case let service = IOIteratorNext(services), service != 0 {
        func property(_ key: String) -> Any? {
            IORegistryEntrySearchCFProperty(service, kIOServicePlane, key as CFString, nil,
                                            IOOptionBits(kIORegistryIterateRecursively | kIORegistryIterateParents))
        }
        if property("idVendor") as? Int == 0x04e8, (property("USB Product Name") as? String)?.hasPrefix("M20") == true {
            return service
        }
        IOObjectRelease(service)
    }
    return nil
}

func printerIsConnected() -> Bool {
    guard let device = findPrinter("IOUSBHostDevice") else { return false }
    IOObjectRelease(device)
    return true
}

/// What the printer's 8-byte status says about toner. Bytes 1 to 3 are its state, byte 4 the percentage.
/// In other states, such as an open cover or no cartridge, the percentage means nothing.
/// Worked out by https://github.com/trapped/wifi-printer
func toner(in status: [UInt8]) -> String? {
    guard status.count == 8, status[4] <= 100 else { return nil }
    let level = "\(status[4])%"
    switch (status[1], status[2]) {
    case (0x01, 0x01), (0x01, 0x03), (0x01, 0x04), (0x01, 0x05): return level     // ready, asleep, printing, warming up
    case (0x05, 0x54): return level + ", running low"
    case (0x05, 0x7c): return level + ", replace it soon"
    case (0x05, 0x44), (0x05, 0xa4): return level + ", replace it now"
    default: return nil
    }
}

/// Asks the printer. It only answers one program at a time, so this fails while something prints;
/// in return, the print system waits for the few milliseconds this takes.
func readToner() -> String? {
    guard let service = findPrinter("IOUSBHostInterface") else { return nil }
    defer { IOObjectRelease(service) }
    guard let printer = try? IOUSBHostInterface(__ioService: service, options: [], queue: nil, interestHandler: nil)
        else { return nil }
    defer { printer.destroy() }
    let reply = NSMutableData(length: 8)!
    var received = 0
    let question = IOUSBDeviceRequest(bmRequestType: 0xc1, bRequest: 2, wValue: 0, wIndex: 0, wLength: 8)
    guard (try? printer.__send(question, data: reply, bytesTransferred: &received, completionTimeout: 2)) != nil
        else { return nil }
    return toner(in: Array((reply as Data).prefix(received)))
}

func isOnCharger() -> Bool {
    IOPSGetProvidingPowerSourceType(nil)?.takeUnretainedValue() as String? == kIOPMACPowerKey
}

@MainActor
final class MenuBar: NSObject, NSApplicationDelegate, NSMenuDelegate {
    let testing = CommandLine.arguments.contains("--click")
    let menu = NSMenu()
    var icon: NSStatusItem?
    var phoneIsOn = false
    var phoneIsPaused = false              // on, but this Mac is not on the home network
    let network = NWPathMonitor()
    var changing: String?                  // what to show while phone printing is being switched
    var awake = IOPMAssertionID(0)
    var toner: String?                     // the last answer; none yet, or not connected
    var askingToner = false

    let printer = NSMenuItem(title: "", action: nil, keyEquivalent: "")
    let tonerLeft = NSMenuItem(title: "", action: nil, keyEquivalent: "")
    let phone = NSMenuItem(title: "", action: #selector(switchPhone), keyEquivalent: "")
    let home = NSMenuItem(title: "This is my home network…", action: #selector(setHome), keyEquivalent: "")
    let keepAwake = NSMenuItem(title: "Keep Mac awake while plugged in", action: #selector(switchAwake), keyEquivalent: "")
    let testPage = NSMenuItem(title: "Print test page", action: #selector(printTestPage), keyEquivalent: "")
    let jobs = NSMenuItem(title: "Open print queue", action: #selector(openQueue), keyEquivalent: "")
    let login = NSMenuItem(title: "Open at login", action: #selector(switchLogin), keyEquivalent: "")
    let quit = NSMenuItem(title: "Quit", action: #selector(quitApp), keyEquivalent: "q")

    func applicationDidFinishLaunching(_ notification: Notification) {
        UserDefaults.standard.register(defaults: ["keepAwake": true])
        menu.autoenablesItems = false
        menu.delegate = self
        for item in [printer, tonerLeft, .separator(), phone, home, keepAwake, .separator(), testPage, jobs, .separator(), login, quit] {
            item.target = self
            menu.addItem(item)
        }
        printer.isEnabled = false
        tonerLeft.isEnabled = false
        if #available(macOS 14.4, *) {
            phone.subtitle = "Only on your home network. Anyone on it can print"
            keepAwake.subtitle = "So phones can find it. Keep the lid open"
        }
        if testing { Task { await click() }; return }

        icon = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        icon?.menu = menu
        Task { await refresh() }
        // Phone printing can also be switched in Terminal: do not keep the Mac awake for nothing
        let timer = Timer(timeInterval: 120, repeats: true) { [weak self] _ in Task { await self?.refresh() } }
        timer.tolerance = 30
        RunLoop.main.add(timer, forMode: .common)
        // Joined or left a network. Which one it is takes macOS a moment longer
        network.pathUpdateHandler = { [weak self] _ in
            Task { @MainActor in
                try? await Task.sleep(for: .seconds(3))
                await self?.refresh()
            }
        }
        network.start(queue: .main)
        // Charger plugged in or out
        let me = Unmanaged.passUnretained(self).toOpaque()
        if let changes = IOPSNotificationCreateRunLoopSource({ me in
            let menuBar = Unmanaged<MenuBar>.fromOpaque(me!).takeUnretainedValue()
            MainActor.assumeIsolated { menuBar.show() }
        }, me)?.takeRetainedValue() { CFRunLoopAddSource(CFRunLoopGetMain(), changes, .commonModes) }
    }

    // MARK: What the menu shows

    func menuWillOpen(_ menu: NSMenu) {
        show()
        Task { await refresh() }
        Task { await askToner() }          // only now, never in the background
    }

    func askToner() async {
        guard !askingToner else { return }
        askingToner = true
        let answer = await withCheckedContinuation { done in
            DispatchQueue.global().async { done.resume(returning: readToner()) }
        }
        askingToner = false
        if let answer { toner = answer }
        show()
    }

    func refresh() async {
        let status = await run(script, ["status"])
        if changing == nil {
            phoneIsOn = status.said.hasPrefix("On")
            phoneIsPaused = status.said.hasPrefix("On, but paused")
        }
        show()
    }

    func show() {
        let connected = printerIsConnected()
        printer.title = "Samsung M2026: " + (connected ? "connected" : "not connected")
        if !connected { toner = nil }
        tonerLeft.title = "Toner: " + (toner ?? (askingToner ? "checking…" : "not known right now"))
        tonerLeft.isHidden = !connected
        let phonesCanPrint = phoneIsOn && !phoneIsPaused
        phone.title = changing ?? (phoneIsPaused ? "Print from phone: paused, not at home" : "Print from phone")
        phone.state = phoneIsOn ? .on : .off
        phone.isEnabled = changing == nil
        home.isHidden = !phoneIsPaused
        home.isEnabled = changing == nil
        keepAwake.state = UserDefaults.standard.bool(forKey: "keepAwake") ? .on : .off
        testPage.isEnabled = connected || testing
        login.state = SMAppService.mainApp.status == .enabled ? .on : .off
        icon?.button?.image = NSImage(systemSymbolName: phonesCanPrint ? "printer.fill" : "printer",
                                      accessibilityDescription: "Samsung M2026")
        icon?.button?.toolTip = "Samsung M2026" + (phonesCanPrint ? ": phones can print" : "")

        // macOS drops this by itself when the app quits
        let wanted = phonesCanPrint && keepAwake.state == .on && isOnCharger()
        if wanted, awake == 0 {
            IOPMAssertionCreateWithName(kIOPMAssertPreventUserIdleSystemSleep as CFString,
                                        IOPMAssertionLevel(kIOPMAssertionLevelOn),
                                        "Phones can print to the Samsung M2026" as CFString, &awake)
        } else if !wanted, awake != 0 {
            IOPMAssertionRelease(awake)
            awake = 0
        }
    }

    // MARK: What the items do

    var script: String { ProcessInfo.processInfo.environment["M2026_SCRIPT"] ?? Bundle.main.path(forResource: "phone-printing", ofType: "sh") ?? "" }

    @objc func switchPhone() { Task { await setPhone(!phoneIsOn) } }

    func setPhone(_ on: Bool) async {
        guard changing == nil else { return }
        changing = on ? "Turning on phone printing…" : "Turning off phone printing…"
        show()
        let result = await run(script, [on ? "on" : "off"])
        changing = nil
        await refresh()
        if !result.worked { tell("Phone printing could not be switched", result.said) }
    }

    @objc func setHome() {
        if !testing {
            let alert = NSAlert()
            alert.messageText = "Is this your home network?"
            alert.informativeText = "Anyone on it will be able to print while phone printing is on. "
                + "It replaces the home network you had before."
            for title in ["Yes, This Is Home", "Cancel"] { alert.addButton(withTitle: title) }
            NSApp.activate(ignoringOtherApps: true)
            guard alert.runModal() == .alertFirstButtonReturn else { return }
        }
        Task {
            let result = await run(script, ["home"])
            await refresh()
            if !result.worked { tell("Your home network could not be set", result.said) }
        }
    }

    @objc func switchAwake() {
        UserDefaults.standard.set(keepAwake.state == .off, forKey: "keepAwake")
        show()
    }

    @objc func printTestPage() {
        Task {
            let page = Bundle.main.path(forResource: "test-page", ofType: "pdf") ?? ""
            let result = await run("/usr/bin/lp", ["-d", printQueue, "-o", "PageSize=A4", "-t", "Test page", page])
            if !result.worked { tell("The test page could not be printed",
                                      "Is Samsung M2026 listed in System Settings, under Printers & Scanners?\n\n" + result.said) }
        }
    }

    @objc func openQueue() {
        let settings = URL(string: "x-apple.systempreferences:com.apple.Print-Scan-Settings.extension")!
        if let center = NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.apple.printcenter") {
            NSWorkspace.shared.openApplication(at: center, configuration: .init())
        } else {
            NSWorkspace.shared.open(settings)         // before macOS had Print Center
        }
    }

    @objc func switchLogin() {
        do {
            if login.state == .on { try SMAppService.mainApp.unregister() } else { try SMAppService.mainApp.register() }
        } catch { tell("Open at login could not be changed", error.localizedDescription) }
        if SMAppService.mainApp.status == .requiresApproval { SMAppService.openSystemSettingsLoginItems() }
        show()
    }

    // Phone printing does not need this app, so quitting must not silently leave it on
    @objc func quitApp() {
        Task {
            await refresh()
            if phoneIsOn, !testing {
                let alert = NSAlert()
                alert.messageText = "Leave phone printing on?"
                alert.informativeText = "It works without this icon, and starts again every time you log in. "
                    + "While it is on, anyone on your home network can print."
                for title in ["Turn Off and Quit", "Leave On and Quit", "Cancel"] { alert.addButton(withTitle: title) }
                NSApp.activate(ignoringOtherApps: true)
                switch alert.runModal() {
                case .alertFirstButtonReturn:
                    await setPhone(false)
                    if phoneIsOn { return }
                case .alertSecondButtonReturn: break
                default: return
                }
            }
            NSApp.terminate(nil)
        }
    }

    func tell(_ what: String, _ why: String) {
        if testing { print("PROBLEM: \(what): \(why)"); return }
        let alert = NSAlert()
        alert.alertStyle = .warning
        alert.messageText = what
        alert.informativeText = why
        NSApp.activate(ignoringOtherApps: true)
        alert.runModal()
    }

    /// For tests: `--click "Print from phone"` does what a click does, then prints the menu.
    func click() async {
        await askToner()
        await refresh()
        if let title = CommandLine.arguments.last, let item = menu.item(withTitle: title), item.isEnabled {
            menu.performActionForItem(at: menu.index(of: item))
            repeat { try? await Task.sleep(for: .seconds(1)) } while changing != nil
            await refresh()
        }
        for item in menu.items where !item.isSeparatorItem && !item.isHidden {
            print(item.state == .on ? "[x]" : "[ ]", item.title, item.isEnabled ? "" : "(grey)")
        }
        print("on charger:", isOnCharger(), "/ keeping awake:", awake != 0)
        exit(0)
    }
}

if CommandLine.arguments.contains("--remove") {       // used by menu-bar.sh before it replaces or deletes the app
    if CommandLine.arguments.contains("--login") { try? SMAppService.mainApp.unregister() }
    let mine = ProcessInfo.processInfo.processIdentifier
    let others = { NSRunningApplication.runningApplications(withBundleIdentifier: Bundle.main.bundleIdentifier ?? "")
        .filter { $0.processIdentifier != mine } }
    others().forEach { $0.terminate() }
    for _ in 0..<50 where !others().isEmpty { RunLoop.main.run(until: Date(timeIntervalSinceNow: 0.1)) }
    exit(others().isEmpty ? 0 : 1)
}
if CommandLine.arguments.contains("--toner") {        // for tests: what a status reply, in hex, would show
    let hex = Array(CommandLine.arguments.last ?? "")
    let reply = stride(from: 0, to: hex.count - 1, by: 2).compactMap { UInt8(String(hex[$0...$0 + 1]), radix: 16) }
    print(toner(in: reply) ?? "not known")
    exit(0)
}
MainActor.assumeIsolated {
    let menuBar = MenuBar()
    NSApplication.shared.delegate = menuBar
    NSApplication.shared.setActivationPolicy(.accessory)
    withExtendedLifetime(menuBar) { NSApplication.shared.run() }
}
