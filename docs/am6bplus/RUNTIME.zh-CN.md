# AM6B Plus 实机改动与复用

根据 2026 年 10 月至 12 月一台 Ugoos AM6B Plus 的实机记录整理，更新于 12 月 24 日。
构建目标为 OpenWrt 25.12.5 ARM64、Flippy `6.6.124-flippy-94+`、SD 启动。下文将原设备观察结果与新镜像的验收分开记录。
密码、密钥、订阅、设备地址表、运行日志和业务数据留在私有备份。

## 新构建会包含什么

- 独立 LuCI 概览温度模块，读取 CPU 和 DDR 温度并随概览自动刷新。
- 固定上游提交与源码压缩包 SHA256 的 `v2dat` OpenWrt 软件包，安装至 `/usr/bin/v2dat`。
- `luci-app-wol`、中文翻译和原有 `etherwake`。
- `python3-requests`、`python3-yaml`，用于已有 Python 维护脚本。
- `vsftpd`，默认关闭；Samba、SFTP、Docker、pip3、Smart ARM64 核心和手动扩容工具继续保留。
- Flippy 原版 AM6 Plus 设备树、`r8152` 自动加载、板载网口发送校验处理和 `ethtool`。
- `wifi-scripts` 的 ucode 实现、`ucode-mod-digest` 和可选的 BCM43752 A2 固件安装工具。初始不开热点。
- 自动加载 `hci_uart`、`snd_usb_audio` 和 `zram`。打包时核对 BCM4362A2 蓝牙固件与无线模块。
- 原生 `zram-swap` 服务。首次启动仅为未设置的选项填入 512 MiB 和 `lz4`，不创建磁盘交换文件。

温度、软件包和依赖属于 rootfs 改动，必须重新运行第一阶段 rootfs 构建。
只重新打包旧 rootfs 会缺少这些功能。普通提交不触发完整固件构建。请使用 [Actions 两阶段流程](README.zh-CN.md)。

## 新卡首次启动与验收

用备用 SD 卡和隔离的直连电脑，保留旧卡。首次启动默认 `eth0` 为 LAN，地址 `192.168.1.1`，可能提供 DHCP。先核对 SSH 主机密钥、设置管理员密码，确认 Windows 的 `Host openwrt` 已指向测试机。以下命令只读取状态。

```powershell
ssh openwrt "uname -r; cat /proc/device-tree/model; grep '^FDT=' /boot/uEnv.txt"
ssh openwrt "ip link; ethtool -i eth0; ethtool -i eth1"
ssh openwrt "python3 -B /usr/libexec/eth0-tx-checksum.py status"
ssh openwrt "cat /proc/swaps; cat /sys/block/zram0/comp_algorithm"
ssh openwrt "ls /sys/class/bluetooth; cat /proc/asound/cards"
```

| 项目 | 怎么判断 |
| --- | --- |
| 启动 | 型号为 Ugoos AM6 Plus，生效的设备树以 `am6-plus.dtb` 结尾。保留原版内核和设备树，暂不合入音频、网口时序和 CPU 调频试验。 |
| 有线 | LAN 上线或更新时，仅在 `eth0` 匹配 `meson8b-dwmac` 驱动时改用软件计算 IPv4/IPv6 发送校验。状态中两个 `active` 值应为 `false`。不改 USB 网卡、接收校验或防火墙流量卸载。插入 RTL8153B 后另核对 `r8152` 绑定和实际接口名，再手动配置 WAN。 |
| 内存 | `/proc/swaps` 应有约 524288 KiB 的 zram，算法显示 `[lz4]`。迁移时不要再启用旧的自建 `zram512` 服务。 |
| 蓝牙 | 确认控制器枚举，再验证 BlueZ、D-Bus 和实际 BLE 广播。镜像不部署 HA 或代配容器总线。 |
| 声音 | 插入 USB 声卡后核对卡名，再做实际播放。原机使用 AB13X 验证过声音，板载 ES8388 模拟输出仍未验证成功。 |

原设备曾出现 ping 正常、SSH 和网页同时超时，接收端抓到校验错误的 SYN-ACK。改用软件发送校验后，两台客户端在同一次开机内恢复。试验内核和时序只通过短测，仍需观察复发。若重现，先记时间、保存接收端抓包、网口计数及内核日志，避免先重启丢失现场。

## BCM43752 A2 无线固件

仅针对 `ugoos,am6-plus` 且 SDIO ID 为 `02D0:AAE8` 的设备。新卡先通过有线管理。公开仓库只提供校验值和安装工具，专用三件套由用户选择导入。已有可用的无线配置时先备份并检查是否存在其他 `brcmfmac` 加载项，避免混用。

**二选一**。在线方式从 [CoreELEC 固定提交](https://github.com/CoreELEC/brcmfmac_sdio-firmware-aml/tree/cc05b0e463ce966d1ccf0230cffa50f7f4dd3376/firmware/brcm) 读取，离线方式使用已放入设备目录的文件。源文件名和摘要见 [assets.lock.json](../../scripts/am6bplus/assets.lock.json) 的 `wifi_on_device`，也接受原机的 `brcmfmac43752-sdio.bin`、`.txt` 和 `.clm_blob`。

```powershell
# 在线下载，设备需要能访问上游
ssh openwrt "am6bplus-wifi-firmware --download"
# 或者从设备上的本地目录导入
ssh openwrt "am6bplus-wifi-firmware --from-dir /tmp/am6bplus-a2"
```

三份文件全部通过 SHA256 校验后才会写入专用固件目录，保留原始 `brcm` 目录。工具拒绝覆盖内容不同的同名文件，最后写入 `/etc/modules.d/31-am6bplus-wifi`，不重载驱动、不重启网络、不改无线密码。可用以下命令复核。

```powershell
ssh openwrt "am6bplus-wifi-firmware --check"
# 下次正常开机后
ssh openwrt "cat /sys/module/brcmfmac/parameters/alternative_fw_path; iw phy"
```

应看到 `am6bplus-bcm43752a2-cc05b0e` 和无线设备，再在 LuCI 中配置地区、频段、加密与密码。文件校验只能确认安装内容。实机还要检查冷启动、客户端连接及双向吞吐。原机同一客户端的板载 AP 在 40/80 MHz 下均约 46–57 Mbps，优先用独立 AP 承担高速无线接入。

## 已刷机设备：只安装温度组件

在 Windows 仓库根目录执行。以自己的 `Host openwrt` 配置为准；新旧设备更换时先核实主机密钥。
上传目录必须是此前不存在的新目录，避免 `scp -r` 将目录重复嵌套。

```powershell
ssh openwrt "test ! -e /tmp/am6bplus-temperature-overlay"
# 仅在上一条命令成功后继续。
scp -O -r .\files\am6bplus openwrt:/tmp/am6bplus-temperature-overlay
scp -O .\scripts\am6bplus\install-temperature.sh openwrt:/tmp/install-temperature.sh
ssh openwrt "sed -i 's/\r$//' /tmp/install-temperature.sh && chmod +x /tmp/install-temperature.sh && /tmp/install-temperature.sh /tmp/am6bplus-temperature-overlay"
```

安装器校验 AArch64、`thermal_zone0=cpu-thermal`、`thermal_zone1=ddr-thermal`，
然后仅安装以下两个文件，保留替换前文件或“原先不存在”的标记：

- `/www/luci-static/resources/view/status/include/15_temperature.js`
- `/usr/share/rpcd/acl.d/luci-am6bplus-temperature.json`

备份位于输出的 `/root/am6bplus-temperature-backups/install.*`。
已有管理会话可能直接生效；如果显示不可用，请退出 LuCI 后重新登录，再刷新概览。
不自动重启 rpcd、uhttpd 或任何网络服务。ACL 仅增加两个温度文件的读取权限，不开放文件写入或命令执行。
传感器不可用或读数异常时显示不可用，不阻止其他概览模块刷新。

回退时仅处理上面两个新增文件：若对应备份有原文件则恢复；若有 `.absent` 标记则删除对应新增文件。
不要删除整个 `acl.d` 或 `status/include` 目录。

## 已刷机设备：独立 ARM64 v2dat

官方 25.12.5 软件源没有此包，旧维护脚本仍需要它；新 mosdns 的 `geo2txt` 不能直接冒充其命令行。
新固件通过本仓库的包配方构建 APK；现有设备可在 Windows 本地构建独立静态程序：

```powershell
powershell.exe -NoProfile -File .\scripts\am6bplus\build-v2dat.ps1 -WorkDir C:\Temp\v2dat-arm64-build
```

需要 Git、curl 和约 1 GiB 临时空间。目录必须不存在。
脚本下载并校验固定 Go 工具链、检出锁定源码、验证 Go 模块，设置 `GOOS=linux`、`GOARCH=arm64`、`CGO_ENABLED=0`。
不把构建工具链加入永久 PATH；输出二进制和 SHA256。不要把产物、缓存或整个工具链提交到 Git。

```powershell
scp -O C:\Temp\v2dat-arm64-build\v2dat openwrt:/tmp/v2dat-arm64
scp -O .\scripts\am6bplus\install-v2dat.sh openwrt:/tmp/install-v2dat.sh
# 将 VERIFIED_SHA256 替换为本地可信构建输出的完整小写 SHA256。
ssh openwrt "sed -i 's/\r$//' /tmp/install-v2dat.sh && chmod +x /tmp/install-v2dat.sh && /tmp/install-v2dat.sh /tmp/v2dat-arm64 VERIFIED_SHA256"
```

独立版本安装在 `/usr/local/bin/v2dat`，不属于 APK 数据库；不覆盖已有版本。
调用它的 cron PATH 应包含 `/usr/local/bin`，或使用完整路径。
已有设备上的 GeoIP `cn`（两份数据）及 GeoSite `cn`、`china-list`、`geolocation-!cn`、`category-ads-all`
共六项解包已在 `/tmp` 验证成功，没有覆盖现用规则。

## 私有配置迁移清单

- 保留新机 SSH 服务端主机密钥；仅从私有备份恢复授权公钥，不发布任何密钥。
- Samba/FTP 账号、共享目录、监听地址和访问权限从私有备份恢复，并限制在 LAN。
  不默认开放匿名访问、根目录共享或 WAN 管理端口；FTP 明文凭据只适合受信任 LAN。
- LAN/WAN、DHCP、DNS、WireGuard、OpenClash 订阅、mosdns 自定义规则和 cron 从私有备份按项迁移。
  修改网络前准备回滚，不直接覆盖整套 x86 网络配置。
- 普通 NAT 使用 fw4/nft；实机采用软件流量卸载，未启用 FullCone 或硬件卸载。
  该偏好不自动覆盖新机的防火墙区域和转发规则。
- Flippy 内核不与官方 armsr kmod ABI 兼容，不安装/升级/重装 kernel 或 kmod；不要 `apk upgrade`。
- SD 扩容仍需手动运行辅助工具。该设备已扩至约 118.7 GiB；不代表新刷卡会自动扩容。

## 定时任务与恢复经验

新版 OpenClash 的旧资源更新命令对应关系：

| 旧命令 | 新命令 |
| --- | --- |
| `openclash_ipdb.sh` | `openclash_geo.sh ipdb` |
| `openclash_geosite.sh` | `openclash_geo.sh geosite` |
| `openclash_geoip.sh` | `openclash_geo.sh geoip` |

都位于 `/usr/share/openclash/`。迁移前备份 `/etc/crontabs/root`，核实实际装入的脚本和现有任务。
不要把本设备的 cron 原文或带凭据的脚本提交到公开仓库。

- 每分钟在线检测已从实机日志确认运行；备份上传尚未完成端到端验证。
- 原机后来将 Cloudflare 优选与 mosdns 更新错开，使用同一把锁，优选走直连并保留 OpenClash 运行。只迁移逻辑，不照搬执行时间。
- 备份输出和临时目录都要排除在备份源外。恢复数据库前先核实磁盘 UUID、挂载点和容器实际绑定目录，再做一次隔离恢复验证。
- uhttpd 曾无响应，只重启网页服务后恢复；触发根因尚未确认，不能据此加入自动重启任务。
- 新增包配方的完整 OpenWrt 编译、重刷后的验收、长期稳定性仍需新构建验证。

## 验证入口

```sh
python3 -B -m unittest discover -s tests/am6bplus -v
node tests/am6bplus/test_temperature.cjs
sh -n scripts/am6bplus/install-temperature.sh
sh -n scripts/am6bplus/install-v2dat.sh
sh -n files/am6bplus/etc/hotplug.d/iface/98-eth0-tx-checksum
```

完整 Python 测试集应在 Linux 执行，包含 `fcntl` 和 POSIX 文件权限测试。
Ubuntu CI 会校验固定上游打包脚本。main 普通 ARM 配置推送还会用锁定源码及 feeds 运行 `make defconfig` 并核对每个显式选项。完整构建另行校验实际 rootfs 中的板级脚本、v2dat ELF 架构、温度扩展、WoL 和 Python 依赖。
