// «Install Local AI» — one-window installer that ships inside Local-AI-Installer.dmg.
// It unpacks the bundled files (Resources/payload.tgz) into ~/Local AI and runs install.sh,
// showing the steps, a progress bar and the full log. Re-running resumes where it stopped.
// Build: setup/make_dmg.sh
import AppKit

let isUK = (Locale.preferredLanguages.first ?? "en").hasPrefix("uk")
func tr(_ uk: String, _ en: String) -> String { isUK ? uk : en }

let home = ProcessInfo.processInfo.environment["LAI_TEST_HOME"] ?? NSHomeDirectory()   // LAI_TEST_HOME — лише для перевірки
let LAI = home + "/Local AI"

final class Installer: NSObject, NSApplicationDelegate, NSWindowDelegate {
    var window: NSWindow!
    let stack = NSStackView()
    // options
    let langPopup = NSPopUpButton()
    let flux3 = NSButton(checkboxWithTitle: tr("Малювання «якісно» — FLUX.3 (+20 ГБ)", "«High quality» drawing — FLUX.3 (+20 GB)"), target: nil, action: nil)
    let computer = NSButton(checkboxWithTitle: tr("Керування комп’ютером — UI-TARS (+10 ГБ)", "Computer control — UI-TARS (+10 GB)"), target: nil, action: nil)
    let threeD = NSButton(checkboxWithTitle: tr("3D-моделі з картинки — Hunyuan3D (+4 ГБ)", "3D models from a picture — Hunyuan3D (+4 GB)"), target: nil, action: nil)
    let diskLabel = NSTextField(labelWithString: "")
    let installBtn = NSButton(title: tr("Встановити", "Install"), target: nil, action: nil)
    // progress
    let stepLabel = NSTextField(labelWithString: "")
    let detailLabel = NSTextField(labelWithString: "")
    let bar = NSProgressIndicator()
    let logView = NSTextView()
    var logScroll: NSScrollView!
    let toggleLog = NSButton(title: tr("Показати подробиці", "Show details"), target: nil, action: nil)
    let openBtn = NSButton(title: tr("Відкрити Local AI", "Open Local AI"), target: nil, action: nil)
    var optionsBox: NSView!
    var progressBox: NSView!

    var proc: Process?
    var step = 0, totalSteps = 12
    var buffer = ""
    var tail: [String] = []
    var logFile: FileHandle?

    func applicationDidFinishLaunching(_ n: Notification) {
        buildMenu()
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 640, height: 560),
                          styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
        window.title = tr("Встановлення Local AI", "Install Local AI")
        window.delegate = self
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 12
        stack.edgeInsets = NSEdgeInsets(top: 24, left: 28, bottom: 24, right: 28)
        stack.translatesAutoresizingMaskIntoConstraints = false
        window.contentView!.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.leadingAnchor.constraint(equalTo: window.contentView!.leadingAnchor),
            stack.trailingAnchor.constraint(equalTo: window.contentView!.trailingAnchor),
            stack.topAnchor.constraint(equalTo: window.contentView!.topAnchor),
            stack.bottomAnchor.constraint(lessThanOrEqualTo: window.contentView!.bottomAnchor),
        ])

        let title = NSTextField(labelWithString: "Local AI")
        title.font = .systemFont(ofSize: 26, weight: .bold)
        let sub = wrap(tr("Власний штучний інтелект на цьому Mac: чат, фото, голос, малювання, код, Telegram-бот. Усе працює локально й безкоштовно.",
                          "Your own AI on this Mac: chat, photos, voice, drawing, code, a Telegram bot. Everything runs locally and free."))
        stack.addArrangedSubview(title)
        stack.addArrangedSubview(sub)

        optionsBox = buildOptions()
        progressBox = buildProgress()
        progressBox.isHidden = true
        stack.addArrangedSubview(optionsBox)
        stack.addArrangedSubview(progressBox)
        for v in [optionsBox!, progressBox!, sub] { v.widthAnchor.constraint(equalTo: stack.widthAnchor, constant: -56).isActive = true }

        if let problem = macProblem() {
            installBtn.isEnabled = false
            diskLabel.stringValue = "❌ " + problem
            diskLabel.textColor = .systemRed
        }
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func wrap(_ s: String, size: CGFloat = 13, color: NSColor = .labelColor) -> NSTextField {
        let t = NSTextField(wrappingLabelWithString: s)
        t.font = .systemFont(ofSize: size)
        t.textColor = color
        return t
    }

    func buildOptions() -> NSView {
        let v = NSStackView()
        v.orientation = .vertical; v.alignment = .leading; v.spacing = 10
        v.addArrangedSubview(wrap(tr("Потрібно: Mac на Apple Silicon (M1 або новіший), 16 ГБ пам’яті, ~60 ГБ вільного місця й інтернет. Завантаження триває від 30 хв до кількох годин — Mac не засне, поки йде встановлення. Якщо щось перерветься, просто запустіть інсталятор знову: він продовжить з того ж місця.",
                                     "Needs: an Apple Silicon Mac (M1 or newer), 16 GB memory, ~60 GB free space and internet. Downloading takes 30 minutes to a few hours — the Mac won’t sleep meanwhile. If anything is interrupted, just run the installer again: it resumes where it stopped."),
                                  size: 12, color: .secondaryLabelColor))
        let langRow = NSStackView()
        langRow.addArrangedSubview(NSTextField(labelWithString: tr("Мова програми:", "App language:")))
        langPopup.addItems(withTitles: ["English", "Українська"])
        langPopup.selectItem(at: isUK ? 1 : 0)
        langRow.addArrangedSubview(langPopup)
        v.addArrangedSubview(langRow)
        let extra = NSTextField(labelWithString: tr("Додатково (можна не вибирати):", "Extras (optional):"))
        extra.font = .boldSystemFont(ofSize: 13)
        v.addArrangedSubview(extra)
        for b in [flux3, computer, threeD] { b.target = self; b.action = #selector(updateDisk); v.addArrangedSubview(b) }
        v.addArrangedSubview(diskLabel)
        installBtn.bezelStyle = .rounded
        installBtn.keyEquivalent = "\r"
        installBtn.target = self; installBtn.action = #selector(install)
        installBtn.controlSize = .large
        v.addArrangedSubview(installBtn)
        if FileManager.default.fileExists(atPath: LAI + "/install.sh") {
            v.addArrangedSubview(wrap(tr("Local AI уже є в папці «Local AI» — інсталятор оновить програму й докачає, чого бракує. Чати, налаштування й моделі залишаться.",
                                         "Local AI is already in the «Local AI» folder — the installer will update it and download whatever is missing. Chats, settings and models stay."),
                                      size: 12, color: .systemOrange))
            installBtn.title = tr("Оновити / докачати", "Update / resume")
        }
        updateDisk()
        return v
    }

    func buildProgress() -> NSView {
        let v = NSStackView()
        v.orientation = .vertical; v.alignment = .leading; v.spacing = 8
        stepLabel.font = .systemFont(ofSize: 15, weight: .semibold)
        detailLabel.font = .monospacedSystemFont(ofSize: 11, weight: .regular)
        detailLabel.textColor = .secondaryLabelColor
        detailLabel.lineBreakMode = .byTruncatingMiddle
        bar.isIndeterminate = false; bar.minValue = 0; bar.maxValue = 1; bar.style = .bar
        v.addArrangedSubview(stepLabel)
        v.addArrangedSubview(bar)
        v.addArrangedSubview(detailLabel)
        bar.widthAnchor.constraint(equalTo: v.widthAnchor).isActive = true
        detailLabel.widthAnchor.constraint(equalTo: v.widthAnchor).isActive = true

        logView.isEditable = false
        logView.font = .monospacedSystemFont(ofSize: 11, weight: .regular)
        logView.textContainerInset = NSSize(width: 6, height: 6)
        logScroll = NSScrollView()
        logScroll.documentView = logView
        logScroll.hasVerticalScroller = true
        logScroll.borderType = .bezelBorder
        logView.autoresizingMask = [.width]
        logScroll.heightAnchor.constraint(equalToConstant: 250).isActive = true
        logScroll.isHidden = true
        toggleLog.bezelStyle = .inline
        toggleLog.target = self; toggleLog.action = #selector(toggleDetails)
        openBtn.bezelStyle = .rounded; openBtn.controlSize = .large; openBtn.keyEquivalent = "\r"
        openBtn.target = self; openBtn.action = #selector(openApp)
        openBtn.isHidden = true
        v.addArrangedSubview(toggleLog)
        v.addArrangedSubview(logScroll)
        logScroll.widthAnchor.constraint(equalTo: v.widthAnchor).isActive = true
        v.addArrangedSubview(openBtn)
        return v
    }

    func buildMenu() {
        let main = NSMenu()
        let appItem = NSMenuItem(); main.addItem(appItem)
        let m = NSMenu()
        m.addItem(withTitle: tr("Сховати", "Hide"), action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        m.addItem(withTitle: tr("Вийти", "Quit"), action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = m
        let editItem = NSMenuItem(); main.addItem(editItem)
        let e = NSMenu(title: "Edit")
        e.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        e.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = e
        NSApp.mainMenu = main
    }

    // ---- checks ----
    func freeGB() -> Int {
        let url = URL(fileURLWithPath: home)
        let v = try? url.resourceValues(forKeys: [.volumeAvailableCapacityForImportantUsageKey])
        return Int((v?.volumeAvailableCapacityForImportantUsage ?? 0) / 1_000_000_000)
    }
    func needGB() -> Int { 60 + (flux3.state == .on ? 20 : 0) + (computer.state == .on ? 10 : 0) + (threeD.state == .on ? 4 : 0) }

    @objc func updateDisk() {
        guard macProblem() == nil else { return }
        let free = freeGB(), need = needGB()
        diskLabel.stringValue = tr("Потрібно ~\(need) ГБ, вільно \(free) ГБ", "Needs ~\(need) GB, free \(free) GB") + (free >= need ? " ✓" : " ✗")
        diskLabel.textColor = free >= need ? .secondaryLabelColor : .systemRed
        installBtn.isEnabled = free >= need
    }

    func macProblem() -> String? {
        var sysinfo = utsname(); uname(&sysinfo)
        let machine = withUnsafeBytes(of: &sysinfo.machine) { String(decoding: $0.prefix(while: { $0 != 0 }), as: UTF8.self) }
        if machine != "arm64" { return tr("Потрібен Mac на Apple Silicon (M1 або новіший).", "Needs an Apple Silicon Mac (M1 or newer).") }
        if ProcessInfo.processInfo.operatingSystemVersion.majorVersion < 13 { return tr("Потрібна macOS 13 або новіша.", "Needs macOS 13 or newer.") }
        return nil
    }

    // ---- install ----
    @objc func install() {
        optionsBox.isHidden = true
        progressBox.isHidden = false
        openBtn.isHidden = true
        logView.string = ""
        step = 0
        totalSteps = 12 + (flux3.state == .on ? 1 : 0) + (computer.state == .on ? 1 : 0) + (threeD.state == .on ? 1 : 0)
        bar.doubleValue = 0
        stepLabel.stringValue = tr("Розпаковую файли…", "Unpacking files…")
        stepLabel.textColor = .labelColor

        guard let payload = Bundle.main.path(forResource: "payload", ofType: "tgz") else {
            return fail(tr("У інсталяторі немає файлів (payload.tgz). Завантажте .dmg ще раз.", "The installer is missing its files (payload.tgz). Download the .dmg again."))
        }
        var flags: [String] = []
        if flux3.state == .on { flags.append("--with-flux3") }
        if computer.state == .on { flags.append("--with-computer") }
        if threeD.state == .on { flags.append("--with-3d") }
        if langPopup.indexOfSelectedItem == 1 { flags.append("--ukrainian") }

        // keep personal settings when updating: env.sh and lang.txt are not overwritten
        let q = { (s: String) in "'" + s.replacingOccurrences(of: "'", with: "'\\''") + "'" }
        let script = """
        set -e
        mkdir -p \(q(LAI)) && cd \(q(LAI))
        EXCL=(); [[ -f env.sh ]] && EXCL=(--exclude ./env.sh)
        /usr/bin/tar -xzf \(q(payload)) $EXCL
        /usr/bin/xattr -dr com.apple.quarantine . 2>/dev/null || true
        mkdir -p cache
        echo "▶ files ready"
        exec /usr/bin/caffeinate -i /bin/zsh ./install.sh \(flags.joined(separator: " "))
        """
        try? FileManager.default.createDirectory(atPath: LAI + "/cache", withIntermediateDirectories: true)
        FileManager.default.createFile(atPath: LAI + "/cache/install.log", contents: nil)
        logFile = FileHandle(forWritingAtPath: LAI + "/cache/install.log")

        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/zsh")
        p.arguments = ["-c", script]
        var env = ProcessInfo.processInfo.environment
        env["HOME"] = home
        env["TERM"] = "dumb"
        env["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
        p.environment = env
        let pipe = Pipe()
        p.standardOutput = pipe; p.standardError = pipe
        pipe.fileHandleForReading.readabilityHandler = { [weak self] h in
            let d = h.availableData
            guard !d.isEmpty else { return }
            self?.logFile?.write(d)
            let s = String(decoding: d, as: UTF8.self)
            DispatchQueue.main.async { self?.consume(s) }
        }
        p.terminationHandler = { [weak self] pr in
            pipe.fileHandleForReading.readabilityHandler = nil
            DispatchQueue.main.async { self?.finished(pr.terminationStatus) }
        }
        do { try p.run(); proc = p } catch { fail(error.localizedDescription) }
    }

    func clean(_ s: String) -> String {
        s.replacingOccurrences(of: "\u{1B}\\[[0-9;?]*[A-Za-z]", with: "", options: .regularExpression)
            .trimmingCharacters(in: .whitespaces)
    }

    func consume(_ chunk: String) {
        buffer += chunk
        // \r-progress lines (downloads) only update the detail label; \n lines go to the log
        while let r = buffer.rangeOfCharacter(from: CharacterSet(charactersIn: "\n\r")) {
            let line = clean(String(buffer[..<r.lowerBound]))
            let isCR = buffer[r.lowerBound] == "\r"
            buffer = String(buffer[r.upperBound...])
            if line.isEmpty { continue }
            detailLabel.stringValue = line
            if isCR { continue }
            appendLog(line + "\n")
            tail.append(line); if tail.count > 12 { tail.removeFirst() }
            if line.hasPrefix("▶ ") {
                let name = String(line.dropFirst(2))
                if name != "files ready" { step += 1 }
                stepLabel.stringValue = name == "files ready" ? tr("Файли розпаковано", "Files unpacked")
                    : tr("Крок \(step) з \(totalSteps): ", "Step \(step) of \(totalSteps): ") + name
                bar.doubleValue = Double(max(step - 1, 0)) / Double(totalSteps)
            }
        }
    }

    func appendLog(_ s: String) {
        let atEnd = logView.visibleRect.maxY >= logView.bounds.maxY - 20
        logView.textStorage?.append(NSAttributedString(string: s, attributes: [.font: NSFont.monospacedSystemFont(ofSize: 11, weight: .regular), .foregroundColor: NSColor.labelColor]))
        if atEnd { logView.scrollToEndOfDocument(nil) }
    }

    func finished(_ status: Int32) {
        proc = nil
        try? logFile?.close(); logFile = nil
        if status == 0 {
            bar.doubleValue = 1
            stepLabel.stringValue = tr("✅ Готово! Local AI встановлено.", "✅ Done! Local AI is installed.")
            detailLabel.stringValue = tr("Ярлик «Local AI» — на робочому столі. Перший запуск триває до хвилини.", "The «Local AI» shortcut is on your Desktop. The first launch takes up to a minute.")
            openBtn.isHidden = false
        } else {
            fail(tr("Встановлення зупинилося. Запустіть інсталятор ще раз — він продовжить з того ж місця.", "Installation stopped. Run the installer again — it resumes where it stopped.")
                 + "\n\n" + tail.suffix(5).joined(separator: "\n"))
        }
    }

    func fail(_ msg: String) {
        stepLabel.stringValue = "❌ " + tr("Помилка", "Error")
        stepLabel.textColor = .systemRed
        detailLabel.stringValue = ""
        let a = NSAlert()
        a.messageText = tr("Не вдалося встановити", "Installation failed")
        a.informativeText = msg + "\n\n" + tr("Повний журнал: ", "Full log: ") + LAI + "/cache/install.log"
        a.addButton(withTitle: tr("Спробувати ще раз", "Try again"))
        a.addButton(withTitle: tr("Закрити", "Close"))
        if a.runModal() == .alertFirstButtonReturn { install() } else { optionsBox.isHidden = false; progressBox.isHidden = true; updateDisk() }
    }

    @objc func toggleDetails() {
        logScroll.isHidden.toggle()
        toggleLog.title = logScroll.isHidden ? tr("Показати подробиці", "Show details") : tr("Сховати подробиці", "Hide details")
        if !logScroll.isHidden { logView.scrollToEndOfDocument(nil) }
    }

    @objc func openApp() {
        NSWorkspace.shared.open(URL(fileURLWithPath: LAI + "/Local AI.app"))
        NSApp.terminate(nil)
    }

    // ---- quitting during install ----
    func killTree(_ pid: pid_t) {
        let t = Process()
        t.executableURL = URL(fileURLWithPath: "/usr/bin/pgrep")
        t.arguments = ["-P", String(pid)]
        let out = Pipe(); t.standardOutput = out
        try? t.run(); t.waitUntilExit()
        for c in String(decoding: out.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self).split(separator: "\n") {
            if let cp = pid_t(c) { killTree(cp) }
        }
        kill(pid, SIGTERM)
    }

    func confirmStop() -> Bool {
        guard let p = proc, p.isRunning else { return true }
        let a = NSAlert()
        a.messageText = tr("Зупинити встановлення?", "Stop the installation?")
        a.informativeText = tr("Завантажене не пропаде: наступного разу інсталятор продовжить з того ж місця.", "Nothing downloaded is lost: next time the installer resumes where it stopped.")
        a.addButton(withTitle: tr("Продовжити встановлення", "Keep installing"))
        a.addButton(withTitle: tr("Зупинити", "Stop"))
        if a.runModal() == .alertFirstButtonReturn { return false }
        p.terminationHandler = nil
        killTree(p.processIdentifier)
        return true
    }

    func windowShouldClose(_ w: NSWindow) -> Bool { confirmStop() }
    func applicationShouldTerminate(_ s: NSApplication) -> NSApplication.TerminateReply { confirmStop() ? .terminateNow : .terminateCancel }
    func applicationShouldTerminateAfterLastWindowClosed(_ s: NSApplication) -> Bool { true }
}

let app = NSApplication.shared
let delegate = Installer()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
