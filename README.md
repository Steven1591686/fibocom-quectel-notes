# Fibocom / Quectel 模组实战笔记

两块 5G 模组的踩坑记录与可复用脚本：

| 模组 | 平台 | 内容 |
|---|---|---|
| **FM650CN**（Fibocom，UDX710） | 展锐 UDX710，定制 Linux 4.14.98 | 刷入 6677 WebUI 后台 + USB 模式解锁 ADB + 后台 DHCP 下发 |
| **RM500Q-GL**（Quectel，SDX55） | 高通，Linux 4.14.206 | 刷固件断电变砖（9008 EDL）后的救砖全过程 |

---

## 目录结构

```
.
├── fm650cn-webui/          # FM650CN 刷 WebUI
│   ├── README.md           #   完整流程：USB模式39 → ADB → 刷入 → 自启 → DHCP
│   ├── dhcp.sh             #   后台 DHCP 下发脚本（dnsmasq on tether）
│   ├── S99dhcp             #   开机自启 + watchdog
│   ├── netsetup.sh         #   早期版本（eth0/sipa_usb0 判断，供参考）
│   └── tools/
│       └── mifi-api.ps1    #   WebUI REST API 命令行工具（登录取 token → 执行 shell）
└── rm500q-gl/              # RM500Q-GL 救砖
    ├── README.md           #   完整流程：EDL → Sahara → Firehose → 分区刷写
    ├── firmware-files.md   #   固件包里哪些文件是必需的
    ├── flash_rm500q.py     #   分片重试刷写脚本（一次一个分区，掉线自动重连）
    └── retry_ops.py        #   只重试失败分区的脚本
```

---

## 三条最有价值的结论

### 1. 高通 EDL 刷写失败，多半是「Sahara 超时」而不是砖

RM500Q 在 EDL（9008）模式下，如果主机 15 秒内没完成 Sahara 握手，PBL 会自动复位重启再进 EDL。
实测节奏：

```
 5.1s  9008=UP    COM4
22.8s  9008=DOWN          ← 复位
24.1s  9008=UP    COM4     ← 1.3s 后回来
38.4s  9008=DOWN          ← 又是 15.6s
```

所以「一会儿掉线一会儿回来」**是正常行为**，不是硬件损坏。
对策：不要整包一次刷完，改成 **一个分区一次会话**，失败自动重连重刷（见 `flash_rm500q.py`）。

### 2. 展锐平台刷后台，关键是把「数据面通道」和「地址下发」分开看

FM650CN 的 WebUI 后台打不开/必须手动设 IP，根因往往不是防火墙，而是**网桥上没有 DHCP 服务**。
它的网络接口叫 `tether`（网桥，成员 `eth0` + `sipa_usb0`，固定 `192.168.225.1/24`），
默认只有 IP、没有 dnsmasq → 电脑只能静态配 IP。

### 3. 通过 Web UI 的 shell API 启动常驻进程，必须重定向输出

`/api/shell` 背后是单线程 HTTP 服务（mongoose）。如果让它启动一个 `while true` 的后台循环而
不重定向 stdout/stderr，这个循环会占住输出管道 → **整个后台失联**（连接超时，只能重启模组）。

```sh
# 错误：会把后台搞死
( while true; do ...; done ) &

# 正确
( while true; do ...; done ) >/dev/null 2>&1 &
```

---

## 免责声明

两套流程都在实机上验证通过，但都属于**改动模组分区/系统配置**的操作：

- RM500Q 刷固件会覆盖全部分区（IMEI、校准数据请先备份）；
- FM650CN 改 `/etc` 的自启项会在模组「恢复出厂/重置」时被清掉，需要重装；
- 操作前请自行确认供电稳定、线材可靠，刷写中断电是变砖的直接原因。

风险自负。
