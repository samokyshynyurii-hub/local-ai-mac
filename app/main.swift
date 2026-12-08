// Local AI — нативне вікно для Open WebUI.
// Відкриття: запускає Ollama, ComfyUI, Open WebUI. Закриття: вивантажує моделі й зупиняє все.
import Cocoa
import WebKit

let LAI = NSHomeDirectory() + "/Local AI"
let FILES = LAI + "/File"
let UI_URL = URL(string: "http://127.0.0.1:8080")!

func currentLang() -> String {
    let s = (try? String(contentsOfFile: LAI + "/app/lang.txt", encoding: .utf8)) ?? "uk"
    return s.trimmingCharacters(in: .whitespacesAndNewlines) == "en" ? "en" : "uk"
}
func tr(_ uk: String, _ en: String) -> String { currentLang() == "en" ? en : uk }

/// Запускає python-скрипт з app/ через Python вебінтерфейсу і чекає завершення.
func runPython(_ script: String, _ args: [String] = []) {
    let p = Process()
    p.executableURL = URL(fileURLWithPath: LAI + "/webui/venv/bin/python")
    p.arguments = ["-I", LAI + "/app/" + script] + args
    p.standardOutput = FileHandle.nullDevice
    p.standardError = FileHandle.nullDevice
    try? p.run()
    p.waitUntilExit()
}

func runScript(_ name: String, wait: Bool) {
    let p = Process()
    p.executableURL = URL(fileURLWithPath: "/bin/zsh")
    p.arguments = [LAI + "/app/" + name]
    p.standardOutput = FileHandle.nullDevice
    p.standardError = FileHandle.nullDevice
    try? p.run()
    if wait { p.waitUntilExit() }
}

let loadingHTML = """
<!doctype html><html><head><meta charset="utf-8"><style>
html,body{height:100%;margin:0;background:#171717;color:#e5e5e5;font:15px -apple-system,sans-serif}
body{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:18px}
.s{width:42px;height:42px;border:4px solid #333;border-top-color:#8b8bff;border-radius:50%;animation:r 1s linear infinite}
@keyframes r{to{transform:rotate(360deg)}} h1{font-weight:600;font-size:22px;margin:0} #t{color:#999}
</style></head><body><h1>Local AI</h1><div class="s"></div><div id="t">__MSG__</div></body></html>
"""

class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate, NSWindowDelegate, NSToolbarDelegate, WKScriptMessageHandler {
    var window: NSWindow!
    var web: WKWebView!
    var timer: Timer?
    var started = Date()
    var stopping = false
    var auxWindows: [String: NSWindow] = [:]

    func applicationDidFinishLaunching(_ n: Notification) {
        // Папка має лежати в домашній теці: ~/Local AI
        let here = (Bundle.main.bundlePath as NSString).resolvingSymlinksInPath
        let expected = ((LAI + "/Local AI.app") as NSString).resolvingSymlinksInPath
        if here != expected {
            let a = NSAlert()
            a.messageText = tr("Перемістіть папку «Local AI» у домашню теку", "Move the “Local AI” folder to your home folder")
            a.informativeText = tr("Папка «Local AI» має лежати тут:\n\(LAI)\n\nЗараз програма запущена з:\n\(here)",
                                   "The “Local AI” folder must be located at:\n\(LAI)\n\nThe app is currently running from:\n\(here)")
            a.runModal()
            NSApp.terminate(nil)
            return
        }
        buildMenu()
        let cfg = WKWebViewConfiguration()
        cfg.websiteDataStore = .default()
        cfg.preferences.setValue(true, forKey: "developerExtrasEnabled")
        // Мову інтерфейсу ставимо один раз — з app/lang.txt (далі можна змінити кнопкою мови)
        let firstLoc = currentLang() == "en" ? "en-US" : "uk-UA"
        let js = """
        if (location.port === '8080' && !localStorage.getItem('lai_locale_init')) {
          localStorage.setItem('locale', '\(firstLoc)'); localStorage.setItem('lai_locale_init', '1'); location.reload();
        }
        """
        cfg.userContentController.addUserScript(WKUserScript(source: js, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        // Диктування зі словом «кінець» (app/dictate.js читається при запуску — правки без перезбирання)
        if let dj = try? String(contentsOfFile: LAI + "/app/dictate.js", encoding: .utf8) {
            cfg.userContentController.addUserScript(WKUserScript(source: dj, injectionTime: .atDocumentEnd, forMainFrameOnly: true))
        }
        cfg.userContentController.add(self, name: "lai")   // мова з меню користувача у WebUI
        cfg.mediaTypesRequiringUserActionForPlayback = []
        // Запис екрана/звуку (getDisplayMedia) — приватне налаштування WebKit, вмикаємо, лише якщо воно є
        let sel = Selector(("_setScreenCaptureEnabled:"))
        if cfg.preferences.responds(to: sel) { cfg.preferences.perform(sel, with: true as NSNumber) }
        web = WKWebView(frame: .zero, configuration: cfg)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.allowsBackForwardNavigationGestures = true

        let screen = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let w = min(1400, screen.width * 0.85), h = min(950, screen.height * 0.9)
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: w, height: h),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Local AI"
        window.contentView = web
        let tb = NSToolbar(identifier: "LocalAIToolbar")
        tb.delegate = self
        tb.displayMode = .iconAndLabel
        tb.allowsUserCustomization = false
        window.toolbar = tb
        window.toolbarStyle = .expanded   // підписи під іконками
        window.center()
        window.setFrameAutosaveName("LocalAIMain")
        window.delegate = self
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)

        web.loadHTMLString(loadingHTML.replacingOccurrences(of: "__MSG__", with: tr("Запускаю…", "Starting…")), baseURL: nil)
        DispatchQueue.global().async { runScript("start.sh", wait: true) }
        started = Date()
        timer = Timer.scheduledTimer(withTimeInterval: 1.0, repeats: true) { [weak self] _ in self?.poll() }
    }

    func setStatus(_ s: String) {
        web.evaluateJavaScript("document.getElementById('t')&&(document.getElementById('t').textContent=\(String(reflecting: s)))")
    }

    func poll() {
        var req = URLRequest(url: UI_URL.appendingPathComponent("health"))
        req.timeoutInterval = 1
        URLSession.shared.dataTask(with: req) { [weak self] _, resp, _ in
            DispatchQueue.main.async {
                guard let self = self, self.timer != nil else { return }
                if (resp as? HTTPURLResponse)?.statusCode == 200 {
                    self.timer?.invalidate(); self.timer = nil
                    self.web.load(URLRequest(url: UI_URL))
                } else {
                    let sec = Int(Date().timeIntervalSince(self.started))
                    self.setStatus(tr("Завантажую моделі та інтерфейс… \(sec) с", "Loading models and interface… \(sec) s"))
                }
            }
        }.resume()
    }

    // ---- закриття: хрестик = вихід ----
    func applicationShouldTerminateAfterLastWindowClosed(_ s: NSApplication) -> Bool { true }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if stopping { return .terminateNow }
        stopping = true
        for w in auxWindows.values { w.close() }
        web.loadHTMLString(loadingHTML.replacingOccurrences(of: "__MSG__", with: tr("Вивантажую моделі та закриваюсь…", "Unloading models and quitting…")), baseURL: nil)
        DispatchQueue.global().async {
            runScript("stop.sh", wait: true)
            DispatchQueue.main.async { NSApp.reply(toApplicationShouldTerminate: true) }
        }
        return .terminateLater
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        NSApp.terminate(nil)
        return false
    }

    // ---- посилання: зовнішні — у браузер ----
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if action.shouldPerformDownload { decisionHandler(.download); return }
        if let u = action.request.url, let host = u.host, !["127.0.0.1", "localhost"].contains(host),
           ["http", "https"].contains(u.scheme ?? "") {
            NSWorkspace.shared.open(u); decisionHandler(.cancel); return
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, decidePolicyFor resp: WKNavigationResponse,
                 decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        decisionHandler(resp.canShowMIMEType ? .allow : .download)
    }

    func webView(_ webView: WKWebView, createWebViewWith c: WKWebViewConfiguration,
                 for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let u = action.request.url {
            if let host = u.host, ["127.0.0.1", "localhost"].contains(host) { webView.load(URLRequest(url: u)) }
            else { NSWorkspace.shared.open(u) }
        }
        return nil
    }

    // ---- завантаження файлів у Local AI/File ----
    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) { download.delegate = self }
    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) { download.delegate = self }

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse,
                  suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) {
        try? FileManager.default.createDirectory(atPath: FILES, withIntermediateDirectories: true)
        let base = (suggestedFilename as NSString).deletingPathExtension
        let ext = (suggestedFilename as NSString).pathExtension
        var url = URL(fileURLWithPath: FILES).appendingPathComponent(suggestedFilename)
        var i = 1
        while FileManager.default.fileExists(atPath: url.path) {
            url = URL(fileURLWithPath: FILES).appendingPathComponent("\(base) (\(i))" + (ext.isEmpty ? "" : ".\(ext)")); i += 1
        }
        completionHandler(url)
    }

    func downloadDidFinish(_ download: WKDownload) {
        NSSound(named: "Glass")?.play()
    }

    // ---- вибір файлів (кнопка «+») ----
    func webView(_ webView: WKWebView, runOpenPanelWith p: WKOpenPanelParameters,
                 initiatedByFrame f: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = p.allowsMultipleSelection
        panel.canChooseDirectories = p.allowsDirectories
        panel.canChooseFiles = true
        panel.beginSheetModal(for: window) { r in completionHandler(r == .OK ? panel.urls : nil) }
    }

    // ---- мікрофон / камера / запис екрана для локального інтерфейсу ----
    func webView(_ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin,
                 initiatedByFrame frame: WKFrameInfo, type: WKMediaCaptureType,
                 decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        decisionHandler(["127.0.0.1", "localhost"].contains(origin.host) ? .grant : .deny)
    }

    // ---- діалоги JS ----
    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage m: String,
                 initiatedByFrame f: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let a = NSAlert(); a.messageText = m; a.runModal(); completionHandler()
    }
    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage m: String,
                 initiatedByFrame f: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let a = NSAlert(); a.messageText = m; a.addButton(withTitle: "OK"); a.addButton(withTitle: tr("Скасувати", "Cancel"))
        completionHandler(a.runModal() == .alertFirstButtonReturn)
    }

    // ---- меню (потрібне для Cmd+C / Cmd+V / Cmd+Q) ----
    func buildMenu() {
        let main = NSMenu()
        let appItem = NSMenuItem(); main.addItem(appItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: tr("Як користуватися", "How to use"), action: #selector(openHelp), keyEquivalent: "/")
        appMenu.addItem(withTitle: tr("Статистика", "Statistics"), action: #selector(openStats), keyEquivalent: "i")
        appMenu.addItem(withTitle: tr("Telegram-боти", "Telegram bots"), action: #selector(openTelegram), keyEquivalent: "t")
        appMenu.addItem(withTitle: tr("Моделі", "Models"), action: #selector(openModels), keyEquivalent: "M")
        let langItem = NSMenuItem(title: tr("Мова / Language", "Language / Мова"), action: nil, keyEquivalent: "")
        let langMenu = NSMenu()
        let uk = NSMenuItem(title: "🇺🇦 Українська", action: #selector(setLangUK), keyEquivalent: "")
        let en = NSMenuItem(title: "🇺🇸 English", action: #selector(setLangEN), keyEquivalent: "")
        uk.state = currentLang() == "uk" ? .on : .off
        en.state = currentLang() == "en" ? .on : .off
        langMenu.addItem(uk); langMenu.addItem(en)
        langItem.submenu = langMenu
        appMenu.addItem(langItem)
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: tr("Відкрити папку з файлами", "Open files folder"), action: #selector(openFiles), keyEquivalent: "o")
        appMenu.addItem(withTitle: tr("Оновити сторінку", "Reload page"), action: #selector(reload), keyEquivalent: "r")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: tr("Закрити Local AI", "Quit Local AI"), action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu

        let editItem = NSMenuItem(); main.addItem(editItem)
        let edit = NSMenu(title: tr("Правка", "Edit"))
        edit.addItem(withTitle: tr("Скасувати", "Undo"), action: Selector(("undo:")), keyEquivalent: "z")
        edit.addItem(withTitle: tr("Повторити", "Redo"), action: Selector(("redo:")), keyEquivalent: "Z")
        edit.addItem(.separator())
        edit.addItem(withTitle: tr("Вирізати", "Cut"), action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: tr("Копіювати", "Copy"), action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: tr("Вставити", "Paste"), action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: tr("Виділити все", "Select All"), action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = edit

        let winItem = NSMenuItem(); main.addItem(winItem)
        let win = NSMenu(title: tr("Вікно", "Window"))
        win.addItem(withTitle: tr("Закрити вікно", "Close Window"), action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        win.addItem(withTitle: tr("Згорнути", "Minimize"), action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        winItem.submenu = win
        NSApp.mainMenu = main
    }

    // ---- панель кнопок угорі ----
    let tbItems: [NSToolbarItem.Identifier] = ["dictate", "models", "telegram", "help", "stats", "diag", "files", "update", "reload"].map { NSToolbarItem.Identifier($0) }

    func toolbarDefaultItemIdentifiers(_ t: NSToolbar) -> [NSToolbarItem.Identifier] {
        [.flexibleSpace] + tbItems
    }
    func toolbarAllowedItemIdentifiers(_ t: NSToolbar) -> [NSToolbarItem.Identifier] {
        [.flexibleSpace, .space] + tbItems
    }

    func tbInfo(_ id: String) -> (String, String, String, Selector) {
        switch id {
        case "dictate": return (tr("Диктування", "Dictation"), "mic",
            tr("Голосовий ввід. Натисніть і говоріть — текст з'явиться в полі повідомлення.\nСкажіть «кінець» — повідомлення надішлеться. Натисніть ще раз — вимкнути. (⌘D)",
               "Voice input. Click and speak — the text appears in the message box.\nSay «send» to send it. Click again to stop. (⌘D)"), #selector(toggleDictate))
        case "models": return (tr("Моделі", "Models"), "cpu",
            tr("Панель «Моделі» праворуч: що встановлено і що зараз займає пам'ять (кнопка ⏏ — вивантажити), пошук і завантаження нових моделей з перевіркою «чи поміститься», сервер для інших програм (Claude Code на локальній моделі). (⇧⌘M)",
               "Models panel (right side): what is installed and in memory (⏏ to eject), search and download new models with a fit check, server for other apps (Claude Code on a local model). (⇧⌘M)"), #selector(openModels))
        case "telegram": return ("Telegram", "paperplane",
            tr("Telegram-боти: хто пише і що бот відповідає, підключення нового бота, дозволені люди (Telegram ID).\nВідкривається панеллю праворуч.",
               "Telegram bots: who writes and what the bot answers, connecting a bot, allowed people (Telegram ID).\nOpens as a side panel."), #selector(openTelegram))
        case "help": return (tr("Довідка", "Help"), "questionmark.circle",
            tr("Відкриває панель праворуч з інструкцією: що вміє Local AI і шпаргалка «що писати» (те саме, що в папці Read Me). (⌘/)",
               "Opens a side panel with the guide: what Local AI can do and a cheat sheet of what to type (same as the Read Me folder). (⌘/)"), #selector(openHelp))
        case "stats": return (tr("Статистика", "Statistics"), "chart.bar.xaxis",
            tr("Відкриває панель праворуч з графіками: скільки запитів, слів (токенів), картинок і часу витратила кожна модель. (⌘I)",
               "Opens a side panel with charts: requests, tokens, images and time per model. (⌘I)"), #selector(openStats))
        case "lang": return (currentLang() == "en" ? "Українська" : "English", "globe",
                             tr("Перемкнути всю програму й відповіді моделей на англійську", "Switch the whole app and model answers to Ukrainian"), #selector(toggleLang))
        case "diag": return (tr("Діагностика", "Diagnostics"), "stethoscope",
            tr("Перевіряє, чи працюють усі частини (моделі, малювання, Telegram), і сам перезапускає те, що зависло.\nРезультат — у панелі праворуч.",
               "Checks that every part works (models, drawing, Telegram) and restarts whatever hung.\nThe result opens in a side panel."), #selector(openDiag))
        case "update": return (tr("Оновити", "Update"), "arrow.down.circle",
            tr("Оновлює Ollama, Open WebUI, ComfyUI і моделі (з резервною копією й автоматичним відкатом).\nВідкриває вікно Термінала; Local AI на цей час закривається.",
               "Updates Ollama, Open WebUI, ComfyUI and models (with backup and automatic rollback).\nOpens a Terminal window; Local AI closes meanwhile."), #selector(openUpdate))
        case "files": return (tr("Файли", "Files"), "folder",
            tr("Відкриває у Finder папку Local AI/File: картинки, документи, ігри — усе, що створила програма",
               "Opens Local AI/File in Finder: pictures, documents, games — everything the app made"), #selector(openFiles))
        case "claude": return ("Claude", "lifepreserver", tr("Підключити / увійти в 🆘 Claude", "Connect / log in to 🆘 Claude"), #selector(openClaudeLogin))
        default: return (tr("Перезавантажити", "Reload"), "arrow.clockwise",
            tr("Перезавантажити сторінку чату (якщо щось зависло чи не оновилось). Чати не зникнуть. (⌘R)",
               "Reload the chat page (if something froze). Chats are kept. (⌘R)"), #selector(reload))
        }
    }

    func toolbar(_ t: NSToolbar, itemForItemIdentifier id: NSToolbarItem.Identifier, willBeInsertedIntoToolbar f: Bool) -> NSToolbarItem? {
        let item = NSToolbarItem(itemIdentifier: id)
        applyTb(item)
        return item
    }

    func applyTb(_ item: NSToolbarItem) {
        let (label, icon, tip, action) = tbInfo(item.itemIdentifier.rawValue)
        item.label = label
        item.paletteLabel = label
        item.toolTip = tip
        let existing = item.view as? NSButton
        let b = existing ?? NSButton()
        b.image = NSImage(systemSymbolName: icon, accessibilityDescription: label)
        b.imagePosition = .imageOnly
        b.bezelStyle = .texturedRounded
        b.isBordered = true
        b.target = self
        b.action = action
        b.toolTip = tip
        b.setAccessibilityLabel(label)
        if existing == nil {   // нова кнопка: обмеження й view лише один раз (повторне призначення під час зміни мови валило програму)
            b.widthAnchor.constraint(greaterThanOrEqualToConstant: 36).isActive = true
            item.view = b
        }
        item.target = self
        item.action = action
    }

    func refreshToolbar() { window.toolbar?.items.filter { tbItems.contains($0.itemIdentifier) }.forEach { applyTb($0) } }   // системний flexibleSpace не чіпати — інакше падіння

    /// Відкрити сторінку панеллю праворуч у вікні чату (як Telegram). Якщо сторінка чату ще не готова — окреме вікно.
    func side(_ key: String, fallback: @escaping () -> Void) {
        web.evaluateJavaScript("window.laiSide ? window.laiSide.open('\(key)') : false") { r, _ in
            if (r as? Bool) != true { fallback() }
        }
    }

    @objc func openDiag() { side("diag") { self.openDiagWindow() } }
    func openDiagWindow() {
        let title = tr("Діагностика Local AI", "Local AI Diagnostics")
        let wait = loadingHTML.replacingOccurrences(of: "__MSG__", with: tr("Перевіряю й виправляю…", "Checking and fixing…"))
        if auxWindows["diag"] == nil { showAux("diag", title: title, url: URL(fileURLWithPath: LAI + "/app/help.html")) }
        if let w = auxWindows["diag"], let v = w.contentView as? WKWebView { v.loadHTMLString(wait, baseURL: nil); w.makeKeyAndOrderFront(nil) }
        DispatchQueue.global().async {
            runPython("diagnose.py", ["--fix"])
            DispatchQueue.main.async {
                self.showAux("diag", title: title, url: URL(fileURLWithPath: LAI + "/app/diagnose.html"))
                self.web.reload()
            }
        }
    }

    @objc func openUpdate() {
        NSWorkspace.shared.open(URL(fileURLWithPath: LAI + "/app/update.command"))
    }

    @objc func toggleLang() { switchLang(currentLang() == "en" ? "uk" : "en") }

    @objc func openClaudeLogin() {
        NSWorkspace.shared.open(URL(fileURLWithPath: LAI + "/app/claude_login.command"))
    }

    // ---- додаткові вікна: довідка, статистика ----
    func showAux(_ key: String, title: String, url: URL) {
        if let w = auxWindows[key], let v = w.contentView as? WKWebView {
            if url.isFileURL { v.loadFileURL(url, allowingReadAccessTo: URL(fileURLWithPath: LAI + "/app")) } else { v.load(URLRequest(url: url)) }
            w.title = title
            w.makeKeyAndOrderFront(nil); return
        }
        let v = WKWebView(frame: .zero, configuration: WKWebViewConfiguration())
        v.navigationDelegate = self
        let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 980, height: 760),
                         styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        w.isReleasedWhenClosed = false
        w.title = title
        w.contentView = v
        w.center()
        w.setFrameAutosaveName("LocalAI_" + key)
        if url.isFileURL { v.loadFileURL(url, allowingReadAccessTo: URL(fileURLWithPath: LAI + "/app")) } else { v.load(URLRequest(url: url)) }
        auxWindows[key] = w
        w.makeKeyAndOrderFront(nil)
    }

    @objc func openHelp() { side("help") { self.openHelpWindow() } }
    func openHelpWindow() {
        var c = URLComponents(url: URL(fileURLWithPath: LAI + "/app/help.html"), resolvingAgainstBaseURL: false)!
        c.queryItems = [URLQueryItem(name: "lang", value: currentLang())]
        showAux("help", title: tr("Як користуватися Local AI", "How to use Local AI"), url: c.url!)
    }

    @objc func openStats() { side("stats") { self.openStatsWindow() } }
    func openStatsWindow() {
        DispatchQueue.global().async {
            runPython("stats_page.py")
            DispatchQueue.main.async {
                self.showAux("stats", title: tr("Статистика Local AI", "Local AI Statistics"),
                             url: URL(fileURLWithPath: LAI + "/app/stats.html"))
            }
        }
    }

    // ---- мова ----
    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) {
        guard let s = m.body as? String else { return }
        if s == "lang:uk" || s == "lang:en" { switchLang(String(s.dropFirst(5))) }
    }
    @objc func setLangUK() { switchLang("uk") }
    @objc func setLangEN() { switchLang("en") }

    func switchLang(_ lang: String) {
        DispatchQueue.global().async {
            runPython("set_lang.py", [lang])
            DispatchQueue.main.async {
                self.buildMenu()
                self.refreshToolbar()
                let loc = lang == "en" ? "en-US" : "uk-UA"
                self.web.evaluateJavaScript("localStorage.setItem('locale','\(loc)'); location.reload();")
                if self.auxWindows["help"]?.isVisible == true { self.openHelpWindow() }
                if self.auxWindows["stats"]?.isVisible == true { self.openStatsWindow() }
                if self.auxWindows["models"]?.isVisible == true { self.openModelsWindow() }
            }
        }
    }

    @objc func openModels() { side("models") { self.openModelsWindow() } }
    func openModelsWindow() {
        showAux("models", title: tr("Моделі — Local AI", "Models — Local AI"),
                url: URL(string: "http://127.0.0.1:8098/?lang=" + currentLang())!)
    }
    @objc func openTelegram() { web.evaluateJavaScript("window.laiTgToggle && window.laiTgToggle()") }
    @objc func openFiles() { NSWorkspace.shared.open(URL(fileURLWithPath: FILES)) }
    @objc func reload() { web.reload() }
    @objc func toggleDictate() {
        web.evaluateJavaScript("window.laiDictate ? window.laiDictate.toggle() : null") { r, _ in
            if let on = r as? Bool, let item = self.window.toolbar?.items.first(where: { $0.itemIdentifier.rawValue == "dictate" }) {
                (item.view as? NSButton)?.image = NSImage(systemSymbolName: on ? "mic.fill" : "mic", accessibilityDescription: nil)
            }
        }
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
