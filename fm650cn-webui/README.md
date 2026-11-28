# FM650CN 刷入 6677 WebUI 后台

> 平台：展锐 UDX710（aarch64，定制 Linux 4.14.98）
> 目标：恢复/安装 6677 管理后台（"5G-MIFI 管理中心"）+ ttyd 网页终端，并让后台能免配置访问。

---

## 一、先解锁 ADB

FM650CN 出厂默认 USB 组合里没有 ADB，必须先切模式。

```at
AT+GTUSBMODE?          → +GTUSBMODE: 36      ← 默认 36 = NCM+AT+MODEM+DIAG+LOG（无 ADB）
AT+GTUSBMODE=39        → OK                  ← 39 = RNDIS+AT+MODEM+DIAG+LOG+ADB
AT+CFUN=1,1            → OK                  ← 必须重启才重新枚举
```

USB 组合对照（手册 V3.8.5）：

| 模式 | 组合 |
|---|---|
| 34 | ECM+AT+DIAG+LOG |
| 35 | ECM+AT+DIAG+LOG+ADB |
| 36 | NCM+AT+MODEM+DIAG+LOG（出厂默认） |
| 37 | NCM+AT+MODEM+DIAG+LOG+ADB |
| 38 | RNDIS+AT+MODEM+DIAG+LOG |
| **39** | **RNDIS+AT+MODEM+DIAG+LOG+ADB** ← 要这个 |
| 40 | MBIM+AT+MODEM+DIAG+LOG |
| 41 | MBIM+AT+MODEM+DIAG+LOG+ADB |

重启后设备管理器出现 `ADB Interface`，PID 从 `0A05`（模式36）变 `0A06`（模式39）：

```
adb devices
# 0123456789ABCDEF   device
```

> 如果刷完 WebUI 后 `adb devices` 找不到设备：`adb kill-server && adb start-server`。
> 仍不行就重新插拔 USB。

---

## 二、WebUI 包内容

```
udx710/
├── loader.sh            ← 主安装脚本（有一处上游 bug，见下）
├── busybox-aarch64      ← 独立 busybox，供 crond 等使用
├── 6677/                ← 后台本体
│   ├── server           ← 主程序（UPX 压缩，mongoose HTTP，端口 6677）
│   ├── start.sh
│   └── Plugins/plugins/ ← 插件目录（*.js）
├── ttyd/                ← 网页终端（端口 7681，**无鉴权 root shell**）
│   └── start.sh
└── 插件开发指南.md
```

### ⚠️ loader.sh 的上游 bug（必须修）

原版第 7 行附近写成了：

```sh
if [! -d "$DTR" ]      # ❌ 缺空格 + 变量名错
```

`[!` 会被当成命令名，判断恒为假，可能导致目录创建逻辑走错分支、把系统写坏
（上游 issue #19 提到过这个错误形态会 brick 设备）。**必须先改成：**

```sh
if [ ! -d "$DIR" ]     # ✅
```

改完顺便确认脚本里有 `chmod +x` 相关处理。

---

## 三、刷入步骤

### 1. 推送到模组

```sh
adb push udx710 /home/root/udx710
adb shell "cd /home/root/udx710 && chmod 755 loader.sh busybox-aarch64 6677/server ttyd/ttyd 2>/dev/null"
```

### 2. 执行安装

```sh
adb shell "cd /home/root/udx710 && sh loader.sh"
```

loader.sh 末尾会做这些事：

```sh
/home/root/busybox-aarch64 crond -b -l 0 -L /tmp/crond.log &
/home/root/6677/start.sh &
/home/root/ttyd/start.sh &
chmod +x /home/root/netsetup.sh 2>/dev/null
[ -f /home/root/netsetup.sh ] && /home/root/netsetup.sh > /dev/null 2>&1 &
```

### 3. 开机自启（sysvinit）

模组用 sysvinit，`/etc/rcS.d/S##<name>` 是启动钩子：

`/etc/init.d/S99mifi6677`：

```sh
#!/bin/sh
(sleep 25; /home/root/loader.sh) &
exit 0
```

```sh
chmod 755 /etc/init.d/S99mifi6677
ln -sf /etc/init.d/S99mifi6677 /etc/rcS.d/S99mifi6677
```

`sleep 25` 是**必须的**：USB/网卡/SIPA 通道要时间枚举，太早执行会失败。

### 4. 验证

```sh
adb shell "netstat -lnt | grep -E '6677|7681'"
# tcp 0 0 0.0.0.0:6677 LISTEN
# tcp 0 0 0.0.0.0:7681 LISTEN
```

浏览器打开：

- 后台：`http://192.168.225.1:6677`（默认密码 `admin`）
- 网页终端：`http://192.168.225.1:7681`（**无密码 root shell，注意安全**）

临时没网时可以用 adb 端口转发：

```sh
adb forward tcp:6677 tcp:6677
adb forward tcp:7681 tcp:7681
# 然后 http://127.0.0.1:6677
```

---

## 四、网络：让后台"免手动设 IP"能访问

### 关键事实

WebUI 固件里，网络接口叫 **`tether`**，是一个网桥：

```
tether = 192.168.225.1/24
         ├── eth0        （RTL8125 千兆网口）
         └── sipa_usb0   （USB 数据面）
```

**但默认没有 DHCP 服务**（`dnsmasq` 进程数为 0）→ 电脑只能静态配 `192.168.225.x` 才能进后台。

### 解决：装 DHCP

`/home/root/dhcp.sh`（见本目录 `dhcp.sh`）核心就一行 dnsmasq：

```sh
/usr/bin/dnsmasq --port=0 --no-resolv --interface=tether --bind-interfaces \
  --dhcp-range=192.168.225.100,192.168.225.200,255.255.255.0,12h \
  --dhcp-option=3,192.168.225.1 \
  --dhcp-option=6,223.5.5.5,114.114.114.114 \
  --dhcp-leasefile=/tmp/dnsmasq-net.leases \
  --pid-file=/tmp/dnsmasq-net.pid \
  --log-facility=/tmp/dnsmasq-net.log
```

再配开机自启 + watchdog（`S99dhcp`，见本目录）：

```sh
cp S99dhcp /etc/init.d/S99dhcp
chmod 755 /etc/init.d/S99dhcp
ln -sf /etc/init.d/S99dhcp /etc/rcS.d/S99dhcp
```

watchdog 每 20 秒检查一次，dnsmasq 掉了自动拉起，顺便解决了"开机时序不确定"的问题。

**实测**：重启后电脑自动获取 `192.168.225.131`（PrefixOrigin=Dhcp），后台 HTTP 200。

关闭：`touch /home/root/dhcp.off`

### 关于 SIPA 通道（老版本固件 / 早期脚本适用）

早期没有 `tether` 网桥的固件里，数据面是 `sipa_usb0`（SIPA 通道）：

- **`sipa_usb0` 绝对不能 `ifconfig down`** —— 会让 SIPA 驱动 `close sipa_usb0`，数据面直接死
- `usb0` 只是 RNDIS 链路（carrier），**不要配 IP**
- 需要 `/proc/net/sfp/tether_scheme=1`（重启丢失，要放启动脚本）
- 同网段只能有一个 `192.168.225.1`（其他接口只摘 IP，不 down）

参考本目录 `netsetup.sh`（会自动判断 eth0 / sipa_usb0，并做 NAT）。

---

## 五、踩坑速查

| 现象 | 原因 | 处理 |
|---|---|---|
| `adb devices` 空 | 模式不是 39，或 adb server 挂了 | `AT+GTUSBMODE=39` + `AT+CFUN=1,1`；`adb kill-server` |
| 后台 6677 连不上但有 IP | mongoose 单线程被占死 | 见下条；或 `AT+CFUN=1,1` 重启 |
| **通过 `/api/shell` 启动常驻进程后整个后台失联** | 后台循环继承 stdout，占住单线程 HTTP 的输出管道 | 启动时必须 `>/dev/null 2>&1 &` |
| 电脑拿不到 `192.168.225.x` | 没有 DHCP 服务 | 装 `dhcp.sh` + `S99dhcp` |
| 模组"重置"后 WebUI 没了 | 重置会清空 `/home/root` 并还原 `/etc` | 重装 loader.sh + S99 钩子 |
| `/etc` 写不进去 | 只读挂载 | `mount -o remount,rw /`（多数固件 `/etc` 本来就可写） |
| 用 MSYS/Git Bash 传文件失败，提示 `C:/Users\root/...` | MSYS 自动把 `/home/root/...` 转成 Windows 路径 | 用 `MSYS2_ARG_CONV_EXCL='*'`，或在 PowerShell/Python 脚本内部自行拼接路径 |
| `adb push` 报 `error: closed` | adb server 被环境反复重启 / 链路抖动 | 改用 Web UI 的 `/api/shell`，或 `adb shell "cat > 文件" < 本地文件` |

---

## 六、安全提醒

1. **ttyd 7681 是免密码 root shell** —— 只在受控网络里开；不想用就停掉 `/home/root/ttyd/start.sh`。
2. **后台默认密码 `admin`** 必须改（`/api/auth/login` 用的是它）。
3. 后台的「AT 调试」页走 ofono D-Bus（`org.ofono.Modem.SendAtcmd`），只支持标准 3GPP 命令：
   `AT` / `AT+CGMM` / `AT+CGMR` / `AT+CGSN` / `AT+CSQ` 可用；
   `ATI`、厂商命令（`AT+GTUSBMODE?` 等）必然 `+CME ERROR: 4`。
   **要发任意 AT 请用模组的 AT 串口**（模式 39 下是 `Fibocom AT (COM7)`，115200 8N1）。

---

## 七、卸载 / 回滚

```sh
rm -f /etc/rcS.d/S99mifi6677 /etc/init.d/S99mifi6677
rm -f /etc/rcS.d/S99dhcp /etc/init.d/S99dhcp
touch /home/root/dhcp.off
rm -rf /home/root/udx710
# 重启后 6677 / 7681 不再监听
```
