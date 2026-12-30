"""Finder front end. AppKit stays on the main thread, WebRTC runs on a worker."""
import asyncio
import ctypes
import queue
import sys
import threading
from types import SimpleNamespace

import AppKit as A
from Foundation import NSObject, NSTimer
from host import run, ROOT


def allowed(framework, symbol):
    lib = ctypes.CDLL(f"/System/Library/Frameworks/{framework}.framework/{framework}")
    check = getattr(lib, symbol)
    check.restype = ctypes.c_bool
    return check()


class Controller(NSObject):
    def setup(self):
        self.events = queue.SimpleQueue()
        self.busy = False
        self.reply = None
        self.job = None
        self.window = A.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            ((0, 0), (540, 508)), A.NSWindowStyleMaskTitled | A.NSWindowStyleMaskClosable,
            A.NSBackingStoreBuffered, False)
        self.window.setTitle_("WisdPi Remote")
        self.window.setReleasedWhenClosed_(False)
        self.window.setDelegate_(self)
        view = self.window.contentView()

        def add(widget, x, y, w, height=26):
            widget.setFrame_(((x, y), (w, height)))
            view.addSubview_(widget)
            return widget

        def label(text, y):
            return add(A.NSTextField.labelWithString_(text), 24, y, 492, 22)

        def button(text, action, x, y, w):
            return add(A.NSButton.buttonWithTitle_target_action_(text, self, action), x,y,w,32)

        self.lan = add(A.NSButton.checkboxWithTitle_target_action_("允许任意 IPv4 连接（仅限可信局域网）",self,"network:"),24,458,495)
        self.login = button("Cloudflare 登录并部署", "cloud:",18,410,212)
        self.copyKey = button("复制口令", "copySecret:",235,410,120)
        self.copyKey.setEnabled_(False)
        label("共享模式", 366)
        self.mode = add(A.NSPopUpButton.alloc().initWithFrame_pullsDown_(
            ((0,0),(100,24)), False), 20,332,500,28)
        self.mode.addItemsWithTitles_(["演示 · 仅测试画面", "仅查看屏幕", "共享屏幕并允许键鼠控制"])
        self.mode.selectItemAtIndex_(1)
        label("自己的 Cloudflare Worker（不使用云端时留空）", 295)
        self.server = add(A.NSTextField.new(),24,263,492)
        self.server.setDelegate_(self)
        self.server.setPlaceholderString_("https://your-worker.workers.dev")
        self.secret = add(A.NSSecureTextField.new(),24,228,492)
        self.secret.setPlaceholderString_("HOST_SECRET")
        self.startButton = button("生成邀请", "start:",19,184,125)
        self.stopButton = button("停止 / 拒绝", "stop:",148,184,132)
        self.link = add(A.NSTextField.new(),24,146,492)
        self.link.setEditable_(False)
        self.link.setSelectable_(True)
        self.link.setPlaceholderString_("临时链接 · 选中后复制到自己的浏览器")
        self.code = add(A.NSTextField.new(),24,98,280)
        self.code.setPlaceholderString_("控制端显示的 10 位验证码")
        self.ok = button("确认本次连接", "accept:",314,94,200)
        self.ok.setEnabled_(False)
        self.status = add(A.NSTextField.wrappingLabelWithString_("请选择模式。演示无需系统隐私权限。"),24,16,492,62)
        self.timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            0.1, self, "poll:", None, True)
        self.window.center()

    def windowWillClose_(self, notification):
        self.stop_(None)
        A.NSApplication.sharedApplication().terminate_(None)

    def controlTextDidChange_(self, notification):
        if notification.object() == self.server:
            self.secret.setStringValue_("")
            self.copyKey.setEnabled_(False)

    def network_(self, sender):
        enabled = not self.lan.state()
        for field in (self.server,self.secret,self.login):
            field.setEnabled_(enabled)
        self.status.setStringValue_("局域网 HTTP 信令没有加密，请勿映射公网端口。" if not enabled else "留空仅限本机；跨网请使用自己的 Worker。")

    def copySecret_(self, sender):
        board = A.NSPasteboard.generalPasteboard()
        board.clearContents()
        board.setString_forType_(self.secret.stringValue(),A.NSPasteboardTypeString)
        self.status.setStringValue_("口令已复制，请存入密码管理器后清理剪贴板。")

    def cloud_(self, sender):
        if self.busy:
            return
        dialog = A.NSAlert.new()
        dialog.setMessageText_("登录 Cloudflare 并创建新的 Worker？")
        dialog.setInformativeText_("使用 npx 下载并运行官方 Wrangler 4，打开浏览器授权，创建公开网址和信令服务。可能产生账户费用。已有 Worker 请直接填写地址与口令。")
        dialog.addButtonWithTitle_("继续")
        dialog.addButtonWithTitle_("取消")
        if dialog.runModal() != A.NSAlertFirstButtonReturn:
            return
        self.busy = True
        for field in (self.startButton,self.login,self.lan,self.server,self.secret,self.copyKey,self.stopButton):
            field.setEnabled_(False)
        events = self.events
        def work():
            from cloud_setup import deploy
            try:
                events.put(("cloud",deploy(ROOT,lambda msg: events.put(("progress",msg)))))
            except RuntimeError as exc:
                events.put(("cloudError",str(exc)))
            except Exception as exc:
                events.put(("cloudError","部署未完成，请检查 Node.js 和网络。"+type(exc).__name__))
        threading.Thread(target=work,daemon=True).start()

    def start_(self, sender):
        if self.busy:
            return
        mode = self.mode.indexOfSelectedItem()
        url = str(self.server.stringValue()).strip()
        key = str(self.secret.stringValue())
        if self.lan.state():
            url = key = ""
        if bool(url) != bool(key):
            return self.status.setStringValue_("请同时填写 Worker 地址和口令，或同时留空。")
        if mode and not allowed("CoreGraphics", "CGPreflightScreenCaptureAccess"):
            self.status.setStringValue_("请在系统设置 → 隐私与安全性 → 录屏与系统录音中允许 WisdPiRemote，然后退出并重新打开。")
            allowed("CoreGraphics", "CGRequestScreenCaptureAccess")
            return
        if mode == 2 and not allowed("ApplicationServices", "AXIsProcessTrusted"):
            return self.status.setStringValue_("请在系统设置 → 隐私与安全性 → 辅助功能中添加 WisdPiRemote，或切换到仅查看。")
        args = SimpleNamespace(lan=bool(self.lan.state()),server=url,secret=key,demo=mode==0,view_only=mode!=2)
        self.copyKey.setEnabled_(False)
        self.status.setStringValue_("正在生成邀请…")
        self.busy = True
        self.failed = False
        self.cancelled = False
        for field in (self.mode,self.startButton,self.server,self.secret,self.lan,self.login):
            field.setEnabled_(False)
        events = self.events

        async def session():
            events.put(("job",asyncio.current_task()))
            await run(args,events)

        def work():
            try:
                asyncio.run(session())
            except asyncio.CancelledError:
                pass
            except TimeoutError:
                events.put(("error","等待超时，请重新生成邀请。"))
            except Exception as exc:
                events.put(("error","启动或连接失败 (" + type(exc).__name__ + ")。请检查权限、端口及 Worker 配置。"))
            finally:
                events.put(("done",None))

        threading.Thread(target=work, daemon=True).start()

    def stop_(self, sender):
        self.cancelled = True
        if self.job and not self.job.done():
            loop = self.job.get_loop()
            if not loop.is_closed():
                loop.call_soon_threadsafe(self.job.cancel)
        self.ok.setEnabled_(False)

    def accept_(self, sender):
        value = str(self.code.stringValue()).strip().lower()
        reply = self.reply
        if reply and not reply.done():
            def deliver():
                if not reply.done():
                    reply.set_result(value)
            reply.get_loop().call_soon_threadsafe(deliver)
        self.ok.setEnabled_(False)
        self.code.setStringValue_("")

    def poll_(self, timer):
        while not self.events.empty():
            event, data = self.events.get()
            if event == "progress":
                self.status.setStringValue_(data)
            elif event in ("cloud","cloudError"):
                self.busy = False
                for field in (self.startButton,self.login,self.lan,self.server,self.secret,self.stopButton):
                    field.setEnabled_(True)
                if event == "cloud":
                    self.server.setStringValue_(data[0])
                    self.secret.setStringValue_(data[1])
                    self.copyKey.setEnabled_(True)
                    self.status.setStringValue_("部署完成。请保存地址和口令，退出后不保留。现在可以生成邀请。")
                else:
                    self.status.setStringValue_(data)
            elif event == "job":
                self.job = data
                if self.cancelled:
                    self.stop_(None)
            elif event == "link":
                self.link.setStringValue_(data)
                self.status.setStringValue_("复制链接到自己的浏览器。邀请有效期为 5 分钟。")
            elif event == "confirm":
                self.reply = data
                self.ok.setEnabled_(not self.cancelled)
                self.status.setStringValue_("请在 2 分钟内输入自己浏览器上的验证码。未知请求请拒绝。")
            elif event == "active":
                self.status.setStringValue_("正在共享 · " + ("允许键鼠操作" if data else "仅查看"))
            elif event == "error":
                self.failed = True
                self.status.setStringValue_(data)
            elif event == "done":
                self.job = self.reply = None
                self.busy = False
                for field in (self.mode,self.startButton,self.server,self.secret,self.lan,self.login):
                    field.setEnabled_(True)
                self.ok.setEnabled_(False)
                self.link.setStringValue_("")
                self.code.setStringValue_("")
                self.network_(None)
                self.copyKey.setEnabled_(bool(self.secret.stringValue()))
                if not self.failed:
                    self.status.setStringValue_("会话已结束。")


if __name__ == "__main__":
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyRegular)
    controller = Controller.alloc().init()
    controller.setup()
    if "--self-test" in sys.argv:
        from av import CodecContext
        import mss
        for resource in ("public/index.html","worker.mjs","wrangler.jsonc"):
            assert (ROOT / resource).is_file()
        assert CodecContext.create("libvpx", "w")
        assert controller.mode.indexOfSelectedItem() == 1
        sys.exit(0)
    controller.window.makeKeyAndOrderFront_(None)
    app.activateIgnoringOtherApps_(True)
    app.run()
