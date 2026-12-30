# WisdPi Remote

个人远程桌面 · 0.2 开发预览

在 Windows、macOS 或 Ubuntu 主机上运行前台程序，通过浏览器查看主显示器、使用键盘和鼠标。每次都需要有人在主机端输入浏览器验证码。控制端无需安装软件。云模式使用你自己的 Cloudflare 账户。

## 运行预览

从 [Actions](https://github.com/tltangliang/wisdpi-remote/actions/workflows/preview.yml) 选择通过的构建，在 Artifacts 下载对应平台压缩包，完整解压后从终端运行。Windows 使用 `./WisdPiRemote.exe`，Ubuntu 使用 `chmod +x WisdPiRemote && ./WisdPiRemote`。macOS 请按下文使用 DMG。预览包未做正式发行签名，若系统阻止启动请使用源码。macOS 构建目标为 Apple Silicon，Ubuntu 为 x86-64 X11，Windows 为 x64。

### macOS Apple Silicon

解压 GitHub 下载包，打开 DMG，把 WisdPiRemote.app 拖入“应用程序”文件夹，推出磁盘映像后从“应用程序”打开。旧版散文件不要与新版混用。此预览仅使用本地临时签名，没有 Apple Developer ID 签名或公证。可在构建日志中核对 DMG 的 SHA-256。遇到恶意软件或损坏警告请停止，保留完整提示，不要关闭系统安全检查。

默认“仅查看屏幕”共享真实桌面。生成邀请，将完整链接复制到控制端浏览器，把网页显示的验证码输入 App 并确认。演示不需要录屏或辅助功能。仅查看需在系统设置 → 隐私与安全性 → 录屏与系统录音中授权；键鼠模式还需要辅助功能。改动后完全退出再打开。云模式在窗口中填写自己的 Worker HTTPS 地址及 HOST_SECRET。点击停止即可结束共享。

以下命令为源码和命令行版本使用。

使用源码时建议 Python 3.12，在项目目录运行以下命令。

```sh
python -m venv .venv
# Windows PowerShell 使用 .venv\Scripts\Activate.ps1
# macOS / Ubuntu 使用 source .venv/bin/activate
python -m pip install -r requirements.txt
python host.py --view-only
```

1. 复制终端中的完整链接到本机 Chrome 或 Edge。默认服务仅监听 127.0.0.1:8765。
2. 在终端输入浏览器显示的 10 位校验码。--demo 演示模式显示动态彩条，禁用远程输入。
3. 断开后重新运行 `python host.py --view-only` 查看主屏幕，或 `python host.py` 允许键鼠控制。避免共享窗口显示自身造成递归。
4. 邀请等待 5 分钟，本机确认限时 2 分钟，单次会话最多 1 小时。按 Ctrl+C 或浏览器断开结束，重连需重新邀请。

## 局域网访问

Mac 勾选“允许任意 IPv4 连接”，其他平台可运行 `python host.py --lan --view-only`。需要键鼠时改选对应模式或移除 --view-only。监听 0.0.0.0:8765，邀请中的 IP 为自动检测结果。如果 VPN、网卡或路由选择有误，将链接里的 IP 替换为主机在同一网络中的 IPv4，保留端口和 # 后的全部字符。只在可信局域网使用，信令和网页通过明文 HTTP 传递，视频通过 WebRTC 传输。不要在路由器上开放该端口。未启用局域网或云模式时仍限本机访问。

## Cloudflare 登录并部署

1. 在被控电脑安装 Node.js 24 LTS（含 npx）。macOS 请用官方安装包或标准 Homebrew 路径。确认自己的 Cloudflare 账户已开通 workers.dev 子域名。
2. Mac 取消局域网选项，点击“Cloudflare 登录并部署”。命令行使用 `python host.py --cloudflare --view-only`。确认后启动官方 Wrangler 4 的 OAuth 登录，在系统浏览器授权。Wrangler 在本机管理授权，可用 `npx wrangler@4 logout` 退出。
3. 授权后在用户账户中创建随机命名的公开 Worker、静态控制页、Durable Objects 信令房间及 HOST_SECRET。请确认可能产生的账户费用。多个账户可先设置 CLOUDFLARE_ACCOUNT_ID。自动部署未开通 TURN，复杂 NAT 仍可能需要手动配置。
4. 将返回的网址及私密口令存入密码管理器。Mac 自动填入，点击“复制口令”可保存；CLI 在本机终端显示一次，请勿分享终端内容。下次直接用地址和口令，不要重复部署。应用不会把口令写入持久配置文件。
5. 生成一次性邀请，控制端无需 Cloudflare 账号。每次仍需本机确认。登录用于授权部署，不作为远程浏览器的身份认证。无需继续使用时，在 Cloudflare 控制台删除对应随机名称的 Worker。

## 手动部署或使用已有 Worker

在自己的 Cloudflare 账户部署 Worker。需要 Node.js 22+ 及 npm。检查 Wrangler 选中的账户和资源名称，避免覆盖同名服务。

```sh
npx wrangler@4 login
npx wrangler@4 whoami
npx wrangler@4 deploy
python -c "import secrets; print(secrets.token_urlsafe(32))"
npx wrangler@4 secret put HOST_SECRET
```

将新生成的随机口令保存到密码管理器，在 Wrangler 提示时输入。HOST_SECRET 未配置时主机注册会被拒绝。只将它输入受信任的自有 Worker 对应的主机程序，切勿发给控制端。

```sh
python host.py --server https://wisdpi-remote.YOUR-SUBDOMAIN.workers.dev --view-only
```

将地址换为部署输出，输入 HOST_SECRET，私下传送临时链接到自己的另一台设备。確認后若需要键鼠控制，重新启动并去掉 --view-only。只批准自己浏览器上的验证码。链接是临时凭证，不要发布截图或分享请求日志。

Worker 提供网页和一次性信令房间，使用 SQLite Durable Objects。默认通过 STUN 尝试直连。若需要中继，在 Cloudflare Realtime 创建 TURN key，然后分别执行 `npx wrangler@4 secret put TURN_ID` 与 `npx wrangler@4 secret put TURN_SECRET`，填入该 key 的 ID 和 secret。中继有用量费用，检查账户账单。删除服务前先结束会话，再在该项目运行 wrangler delete，并在控制台单独撤销 TURN key。

## 平台范围与限制

- Windows 仅支持当前普通登录桌面，UAC 安全桌面和锁屏不在范围内。
- macOS 需为实际运行程序授权屏幕录制及辅助功能，授权后重新启动。Intel Mac 未构建验证。
- Ubuntu 需图形会话，选择 Ubuntu on Xorg。Wayland、无头主机暂不支持。
- 目标上限 1080p / 15 fps，基础英文键盘与鼠标。暂无音频、文件传输、中文输入法同步、开机自启或无人值守。
- 这是需信任自己 Worker 和页面代码的开发预览。没有独立设备身份认证或公网安全审计。请先用测试机，不要授权敏感桌面。

## 验证与路线

`node --test test.mjs` 检查信令规则和网页语法。`python smoke.py` 验证本机 WebRTC 视频、数据通道和断开。Linux CI 还使用 Chrome 测试打包程序的合成视频及 Xvfb 局域网访问。测试不读取真实桌面。

下一阶段先验证三平台真机输入、跨网直连和 TURN，再做设备配对及撤销、Passkey 登录、Wayland Portal 和硬件加速。无人值守应独立启用，带有本机可见状态及立即停用入口。
