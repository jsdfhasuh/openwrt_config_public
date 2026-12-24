# AM6B Plus：OpenWrt 25.12.5 两阶段 Actions

**2026-12-24 更新**　新卡请从第一阶段重新构建。此次同时改了用户空间和 SD 打包，旧 rootfs 缺少网口脚本、无线工具和 zram 服务。已在用的卡不会自动变化。先看[实机经验、无线固件安装和验收](RUNTIME.zh-CN.md)。

## 两条工作流

1. `AM6B Plus - Build ARM64 rootfs 25.12.5`：从锁定的官方源码和 feeds 构建 `armsr/armv8` 用户态 rootfs。
2. `AM6B Plus - Package SD with pinned unifreq packit`：下载第一条的指定成功运行产物，真正执行固定版本 unifreq/openwrt_packit 的 S922X 入口，经可审计的 AM6/SD-only 安全适配后生成镜像。

第二条不是使用早期自制 ext4 组装器冒充上游；当前保留上游 FAT + Btrfs 的磁盘格式、rootfs/boot 解包和快照路径。上游源码固定在 `a46b4f5d201ab99eba0ddc7c2e7cd67412fc3d5c`，不是每次拉取浮动 master。

## 以后怎样自己构建

- Actions 页面选第一条 → Run workflow → 选择并行任务数（建议 2）→ 运行。
- 第一条在同仓库 main 分支成功后，第二条自动接续打包。PR/fork 的产物不会进入这条自动路径。
- 若仅需重新打包，在第二条 Run workflow 填入成功 rootfs 的数字 run ID。不能填 artifact ID，也不会模糊选择“最新”产物。
- 普通 ARM 配置提交只运行回归检查。main 上涉及指定 ARM 文件且提交信息含 `[build-am6bplus]` 时才会自动启动完整构建。
- 第一条 artifact 名为 `am6bplus-rootfs-运行ID-尝试次数`；第二条为 `am6bplus-packit-运行ID-尝试次数`。镜像、日志、完整配置、来源、补丁和 SHA256 都随产物保留 14 天，不自动发 Release。
- 失败不自动重编到绿，日志会尽可能保留。云 runner 空间不足会停止，不清空其他目录。

第二条校验 source workflow、仓库、main、事件、成功终态、run ID、attempt、head SHA、artifact ID、rootfs/config/锁文件摘要。打包脚本检出本次工作流的可信 main 提交；rootfs 原提交与打包提交分别记录，源锁文件必须一致，避免把其他运行或版本的产物混用。

## 从 x86 迁移到 ARM64 的应用与板级配置

参考用户仓库 `a475f7a2214da748ca229fcd4bb9fb6a81a32964` 的 x86.config。全部 472 个选中条目的迁移处理见 `x86-package-migration.csv`。

显式包配置以 `configs/am6bplus/seed.config` 为准，包括 Argon 配置及主题、banIP、commands、ddns-go、firewall、mosdns、OpenClash、APK 软件包管理、Samba4、ttyd、UPnP，以及 AdGuard Home、Python3、pip3、WireGuard、SFTP、诊断/磁盘工具等。

- nft-qos 已按用户决定舍弃；官方因多个未修问题将其删除，不盲搬旧版。
- 后续按用户要求加入 Docker daemon/UI 和 WoL 页面；mwan3/OpenWrt2020 主题仍未加入。
- containerd/runc 不等于完整 Docker 产品；目前已显式选择 docker、dockerd 和 dockerman。
- attendedsysupgrade 不适用于这种外部内核 SD 适配，排除其页面和通用升级入口。
- x86 驱动、GRUB 和固件不迁移；库和依赖由 ARM64 Kconfig 重算。
- 新 mosdns 依赖 geo2txt；为旧维护脚本另外加入固定源码的 v2dat，不替换 geo2txt。
- 不复制原 custom.sh 的自动格式化盘逻辑、固定 AdGuard Home 凭据或 x86 核心。

2024 年找回的 ARM 配置只作历史参考，不能证明现卡内核/启动参数。每个显式配置项在 make defconfig 后核对；缺包或依赖丢失会直接失败。

## 上游 packit 的必要适配

- 固定源码、boot/kernel/modules/DTB/firmware，摘要不符停止，不拉浮动内核。
- 启动文件只允许一个生效的 `FDT=/dtb/amlogic/meson-g12b-ugoos-am6-plus.dtb`，使用 Flippy 原包的 Plus 设备树并校验 SHA256。未带入音频试验设备树或网口试验内核。
- 检查板载 Wi-Fi、蓝牙、USB 声卡和压缩交换内存所需的内核选项、模块与蓝牙固件。板载 LAN 默认采用软件发送校验。Wi-Fi 专用固件需要用户在新卡上单独导入。
- 调用上游实际镜像、分区、文件系统、解包、fstab/快照函数；构建机 loop 和挂载只管理本次创建的资源，禁止全局 losetup -D。
- 不注入原 first_run 自动分区/格式化、不提供 eMMC 安装/在线升级/备份命令，不写 raw FIP。
- 跳过固定密码、应用强制改写以及依赖旧 opkg 数据库的非必要注入，不伪建 opkg 数据库；以实际 APK/rootfs 文件检查作为准入。
- 完整局部补丁和上游原文件/修改后摘要进入 artifact，源文件不符合精确预期就停止。

原 README 的长依赖清单主要为 eMMC 安装和在线升级服务，不全部等于 SD 启动必需。本流程单列 runner 主机工具、目标系统包和选用应用，见 DEPENDENCIES.md。block-mount 必须存在，不能只写 UCI fstab 就声称会挂载 /boot。

## 必须理解的实验限制

这不是 OpenWrt 官方 AM6B Plus 整机移植，AM6 Plus 上游映射不是每个 AM6B Plus 硬件修订的实机保证。
先用备用 SD 卡，保留现卡；首次电脑直连隔离网络（默认 eth0 / 192.168.1.1，可能提供 DHCP），不要接生产网络。设置管理员密码后再配置应用。

随上游资产附带的 Amlogic 启动脚本含 saveenv，SD 启动也可能更改持久 bootloader 环境。没有写 eMMC 镜像不等于绝对不改启动环境。

外置内核与官方 armsr APK 的内核 ABI 不一致。保留原 APK 数据库并不使其与替换后的模块文件一致。不得对 kernel/kmod 做 install/upgrade/fix/reinstall，不做 blanket apk upgrade；普通应用也可能间接拉入 kmod，须审查依赖。禁用某些 kmod 源不等于彻底隔离这一风险。用户态 APK 操作仍需设备验证，更新优先重建整镜像。

OpenClash、mosdns、DDNS、AdGuard Home、UPnP、banIP、Docker/containerd、Samba、FTP、ttyd 初始禁止自启动，先配置后启用。不自动迁移旧密码、订阅、网络或防火墙。

历史实机结果与新卡验收步骤见 [RUNTIME.zh-CN.md](RUNTIME.zh-CN.md)。构建和打包以对应 GitHub Actions 与产物 STATUS/manifest 为准。每张新卡仍要单独验证启动、网络、温控、Wi-Fi、容器和备份恢复。


### 只修复打包而复用成功 rootfs

打包 Action 使用本次可信 main 工作流提交中的打包代码，源 rootfs 仍固定到输入的
成功 run/attempt/artifact/原配置 SHA；两个提交号分别记录，源锁文件必须一致。
仅当用户空间文件、软件包、来源锁和内置工具仍与当前版本兼容时，才能输入成功 rootfs 的 run ID 单独打包。打包前会重新校验 rootfs 内容。
也支持 main 上涉及打包脚本的提交中显式写入 `[pack-am6bplus:数字runID]`，
触发一次只打包运行。普通 push 不打包；失败、PR、外部仓库或非 main rootfs 拒绝。


2026-10-12 按用户要求新增 `python3-pip`，其他包和固定源不变。
构建完成后用最终包清单与 rootfs 中的 pip3 文件核对；旧版不含 pip 的 artifact 保留。

手动扩容工具随新版根分区预装：`/usr/sbin/am6bplus-grow-sd`。
说明：`/usr/share/doc/am6bplus-grow-sd/README.zh-CN.md`。没有开机自动执行钩子。
先只读预览并备份，再按两阶段步骤操作；2026-10-18 已在一张 128GB SD 上完成约 118.7 GiB 根分区扩容。


### Docker / Home Assistant Container

新增 Docker 27.3.1 引擎、CLI、LuCI Docker 管理及中文翻译，保留 pip3 和手动扩容工具。
打包时移除 dockerd/containerd 的自启动链接；不自动拉取 Home Assistant，不自动扩容。
先按扩容说明完成 SD 两阶段扩容并确认容量，再手动启用 Docker；默认数据目录为 /opt/docker。
未扩容时根分区仍为 3GiB，即使 SD 标称 128GB 也不能直接容纳长期容器/历史数据库。
保留原 firewall4/iptables-nft；上游 dockerd 配置提示 fw4 兼容层存在限制，
网络、防火墙与设备发现必须实机验证，不自动替换防火墙或开放端口。
Home Assistant Container 自带 Python，不依赖宿主 pip3；没有 Supervisor/apps。
Home Assistant、USB/蓝牙透传和长期容器稳定性仍需单独验收；实卡扩容已有上述一次验证。


### OpenClash Smart ARM64 内核

按用户指定的 OpenClash Smart 分支，替换此前内置的 Mihomo v1.19.32，
统一安装在 `/etc/openclash/core/clash_meta`。每次构建都会记录所用的 core 提交及压缩包与 ELF 二进制 SHA256。
不会安装 amd64-v3 包，不执行下载的内核；只验证 ELF64 AArch64 和权限。
OpenClash 类型设置为 Smart，但服务仍关闭，也没有订阅、代理规则或网络修改。
锁文件保留 previous_mihomo 历史信息供回退；该旧内核不再同时安装。
自动打包固定检出对应成功 rootfs 的提交，避免排队期间的内核锁变化串版；
手动/显式打包提交仍分别记录源 SHA 和打包 SHA，并校验锁摘要一致。


默认每次构建开始时解析官方 core 分支最新提交，随后整轮固定该提交中的 Smart ARM64 包。
手动触发时可填写 openclash_core_commit（完整40位官方提交号）回退；留空为当次最新。
解析/网络/校验失败直接停止，不悄悄退回旧版。resolved-core.json 记录提交、固定URL、
官方校验文件摘要、压缩包摘要与实际ELF摘要，随 schema 2 rootfs artifact 保存并校验。
打包沿用该记录，绝不再次解析最新；旧 schema 1 构建使用自身历史提交的打包代码。
SHA256用于完整性校验，不等于数字签名或实机兼容性保证。

### RTL8153B USB 网卡自动加载

打包适配会停用原 armsr 的模块加载目录，并生成 Flippy 专用的
`/etc/modules.d/20-am6bplus`；其中必须包含 `r8152`，仅附带驱动和固件并不会自动加载。
打包时检查 `CONFIG_USB_RTL8152`、对应驱动及 `rtl_nic/rtl8153b-2.fw`，缺失则停止。
不通过 APK 安装官方 armsr 的 kmod 来修复外置 Flippy 内核。

2026-10-18 实机验证：旧镜像插卡后 USB 可枚举，但未绑定驱动；手动 `modprobe r8152`
后固件加载成功并生成 `eth1`。后续该设备已验证重启后识别、千兆全双工协商和实际出网；未验证长期稳定性或满速吞吐。
单独的 `r8152` 修复位于打包阶段。本次同时更新了根文件系统，需要重新构建。
不会自动把 USB 网口加入 LAN/WAN，也不会重启设备或执行 SD 扩容。

### 设备复用与迁移

有线校验、无线固件、蓝牙、USB 音频、zram、温度组件、v2dat、WoL 和私有配置迁移边界见 [实机改动与复用](RUNTIME.zh-CN.md)。
公开仓库只保存可复用代码和步骤，不保存现用密码、密钥、订阅、备份或运行日志。
