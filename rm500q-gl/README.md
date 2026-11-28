# RM500Q-GL 救砖实录（高通 SDX55 / EDL 9008）

> 场景：刷固件过程中断电 → 模块进 9008（EDL）→ 一会儿掉线一会儿重连 → 完整救回。

---

## 一、先判断是不是真"砖"

接 USB 看设备管理器 / `lsusb` / PnP，按 VID:PID 判读：

| VID:PID | 名称 | 含义 |
|---|---|---|
| `05C6:9008` | Qualcomm HS-USB QDLoader 9008 | **EDL 模式**，可救 |
| `05C6:900E` | Qualcomm HS-USB Diagnostics | 诊断模式 |
| `2C7C:0800` | Quectel ... | **正常启动**（AT/Modem/Diag/NMEA/ADB 都会出来） |
| `0E8D:2000` | PreLoader USB VCOM | MTK 的下载模式（本项目无关） |

**只要还是 9008，就说明 boot ROM 完好，可以救。**

Windows 下快速查：

```powershell
Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like 'USB\VID_05C6*' } |
  Select-Object FriendlyName,Status | Format-Table -AutoSize
[System.IO.Ports.SerialPort]::GetPortNames()
```

---

## 二、为什么它"一会儿掉线一会儿又回来"

这是 **Sahara 超时复位**，不是坏了。PBL 在 EDL 里等主机完成握手，超时（实测约 15 秒）就复位重启再进 EDL。

实测采样（60 秒）：

```
 5.1s  9008=UP    COM=[COM4]
22.8s  9008=DOWN  COM=[COM4]     ← 复位
24.1s  9008=UP    COM=[COM4]     ← 1.3 秒后回来
38.4s  9008=DOWN                 ← 又是约 15.6 秒
```

**结论：看到周期性掉线不要慌，它的固件没坏，只是没人在窗口内跟它握手。**

---

## 三、准备材料

### 1. 固件包（以 `RM500Q-GL.zip` 为例，818 MB）

```
RM500Q-GL/
├── QFlash_V8.0_CN/QFlash_V8.0/QCMM/CH1/     ← Quectel 官方刷机工具里的高通分支
│   ├── QSaharaServer.exe                     ← Sahara 握手 + 送 firehose
│   ├── fh_loader.exe                         ← Firehose 刷写
│   └── ...
└── RM500QGLABR13A03M4G_01.203.01.203/update/ ← 固件本体
    ├── firehose/
    │   ├── prog_firehose_sdx55.mbn           ← SDX55 引导器（必需）
    │   ├── rawprogram_nand_p4K_b256K_update.xml  ← 分区表（NAND，4K页/256K块）
    │   ├── patch_p4K_b256K.xml               ← 补丁
    │   └── partition_complete_p4K_b256K.mbn  ← 分区表镜像
    ├── sbl1.mbn / tz.mbn / devcfg.mbn / hyp.mbn / abl.elf / uefi.elf / xbl_cfg.elf
    ├── NON-HLOS.ubi                           ← 基带（81 MB）
    ├── sdxprairie-sysfs.ubi                   ← 根文件系统（84 MB）
    ├── sdxprairie-boot.img / recoveryfs.ubi / usrdata.ubi / oemdata.ubi
    └── md5.txt                                ← 校验清单
```

固件包里 **QFlash 自带的就是标准高通工具链**（`QSaharaServer.exe` + `fh_loader.exe`），
不需要另外装 QFIL。只要把 `QCMM/CH1` 解出来即可。

### 2. 校验固件完整性

`md5.txt` 的格式是 `FILE:\路径:MD5`（注意不是 `md5sum` 格式）：

```python
import hashlib, os
base = r"C:\path\to\RM500Q-GL-fw"
ok = bad = miss = 0
for line in open(os.path.join(base, "md5.txt"), encoding="utf-8", errors="replace"):
    line = line.strip()
    if not line.startswith("FILE:"):
        continue
    name, want = line[5:].rsplit(":", 1)
    p = os.path.join(base, name.replace("\\", os.sep))
    if not os.path.exists(p):
        print("MISS", name); miss += 1; continue
    h = hashlib.md5(open(p, "rb").read()).hexdigest().upper()
    if h == want.upper(): ok += 1
    else: print("BAD", name); bad += 1
print(f"OK={ok} BAD={bad} MISS={miss}")
```

实测：`OK=26 BAD=0 MISS=1`（缺的那个 `upgrade/targetfiles.zip` 属于 OTA 分支，EDL 刷写不需要）。

### 3. 驱动

装 Qualcomm 的 QDLoader 驱动（Qualcomm USB Driver / 或 Quectel 驱动包里的 QC 部分）。
装好后 9008 会带一个 COM 口（本次是 `COM4`）。

---

## 四、刷写流程

> 三个 exe 都在 `QCMM/CH1` 目录下执行。以下命令是 `cmd` 语法。

### 步骤 1：Sahara 握手 + 送 firehose

```bat
cd /d <解压目录>\QFlash\QCMM\CH1

QSaharaServer.exe -u 4 -s "13:<固件目录>\update\firehose\prog_firehose_sdx55.mbn" -v 1
```

- `-u 4` 等价于 `-p \\.\COM4`（`-u` 会自动补 `\\.\COM` 前缀）
- `-s 13:...` 中 `13` 是 **DeviceProgrammer（firehose）的 image ID**，SDX55 用 13

成功时的关键输出：

```
270796 bytes transferred in 0.046000 seconds (5.6142MBps)
File transferred successfully
SAHARA_WAIT_DONE_RESP received with SAHARA_MODE_IMAGE_TX_PENDING=0x00000000
Target requested image 13 which is DeviceProgrammer. Forcing QUIT. ** All is well ** SUCCESS!!
Sahara protocol completed
```

看到 `SUCCESS` 就说明 **boot ROM 接受并运行了 firehose**，设备已经进入 Firehose 模式。

> ⚠️ 此时设备在等 firehose 命令，**尽快执行下一步**。中间隔太久（我踩过）会被复位回 Sahara。

### 步骤 2：Firehose 刷分区

整包一次刷（大文件容易中途掉线，能过就过）：

```bat
fh_loader.exe --port="\\.\COM4" ^
  --sendxml="<固件目录>\update\firehose\rawprogram_nand_p4K_b256K_update.xml" ^
  --search_path="<固件目录>\update\firehose" ^
  --memoryname=nand --noprompt --showpercentagecomplete --zlpawarehost=1 ^
  --maxpayloadsizeinbytes=524288 --verbose
```

关键参数：

| 参数 | 作用 |
|---|---|
| `--memoryname=nand` | 这份固件是 NAND（4K 页 / 256K 块），必须声明 |
| `--search_path` | XML 里写的是 `..\tz.mbn`，所以指向 `update\firehose`，`..` 正好回到 `update` |
| `--maxpayloadsizeinbytes` | 调小（512KB）能明显提高长文件成功率 |
| `--zlpawarehost=1` | 零长度包处理，高通工具标准参数 |
| `--noprompt` | 不交互，适合脚本化 |

正常进度长这样：

```
19:49:59: INFO: {<program> FILE: '...\update\firehose\..\sdxprairie-boot.img'}
19:50:01: INFO: Overall to target  1.359 seconds (7.16 MBps)
19:50:01: INFO: {percent files transferred   6.29%}
```

### 步骤 3：如果中途掉线 → 用分片重试

整包刷在 6%~50% 之间随机掉线（Sahara 复位）。用 `flash_rm500q.py`：

```bat
python flash_rm500q.py
```

它的做法是：**解析 rawprogram XML，把每个 `<erase>` / `<program>` 拆成单独一次会话**，
每个操作前重新跑一次 `QSaharaServer`，失败自动重试（默认 6 次）。
实测能啃下 34/37 个操作：

```
[ 1/37] OK   erase   erase@1
[ 4/37] OK   program partition_complete_p4K_b256K.mbn
[ 6/37] OK   program ..\tz.mbn
...
[25/37] OK   program ..\sdxprairie-boot.img
[29/37] FAIL program ..\NON-HLOS.ubi        ← 81 MB，撑不过一次写
[35/37] FAIL program ..\sdxprairie-sysfs.ubi ← 84 MB
```

### 步骤 4：刷 patch

全部分区写完后执行（只改 MIBIB 的两个字段：磁盘块数上限 + CRC）：

```bat
fh_loader.exe --port="\\.\COM4" --sendxml="<固件目录>\update\firehose\patch_p4K_b256K.xml" ^
  --search_path="<固件目录>\update\firehose" --memoryname=nand --noprompt ^
  --showpercentagecomplete --zlpawarehost=1
```

### 步骤 5：验证

```
ATI            → Quectel / RM500Q-GL / Revision: RM500QGLABR13A03M4G
AT+CGSN        → IMEI
AT+CPIN?       → +CPIN: READY（插卡后）
```

设备管理器应出现：`Quectel USB AT Port` / `Modem` / `Diag` / `NMEA` / `ADB Interface`，
VID:PID 从 `05C6:9008` 变成 `2C7C:0800`。

---

## 五、关于"短接触点"与"分区修复"的说明（重要）

本次救砖的实际经过：

1. 先用 Sahara + 分片重试刷成了 **34/37** 个分区（`sbl1`、`tz`、`xbl_cfg`、`uefi.elf`、`abl.elf`、
   `boot.img`、`recoveryfs.ubi`、`usrdata.ubi` 等都写进去了），只剩 `NON-HLOS.ubi`(81MB)、
   `sysfs.ubi`(84MB)、`aop.mbn` 三个没写。
2. 此时设备**完全不枚举了**（USB 上没有任何 `05C6` 设备、没有 COM 口）——因为 `sbl1` 已写入，
   它开始尝试启动，但系统分区不完整，卡在半路。
3. 之后短接模块刷机触点再上电，出现了 **DM 串口**，一次刷完整个固件，成功恢复。

**结论（机主判断，本文采信）：**

> 刷写端口能重新出现，**主因是此前已经修复了相关关键分区**（sbl1 等引导链已就位），
> 短接触点大概率不是决定性因素。

也就是说：短接只是"促使它重新枚举"的一种手段，**真正让它可刷的是前面的分区修复进度**。
因此本流程的重点应放在 **分片刷写把引导链写对**，而不是依赖短接。

> 若要复现，建议顺序：先分片刷到无法再进 9008 → 断电重启观察能否回落 EDL →
> 仍不行再考虑短接触点（短接前确认触点定义，短接错可能损坏）。

---

## 六、踩坑速查表

| 现象 | 原因 | 处理 |
|---|---|---|
| `Sahara` 报 `Failed to open com port handle` | 设备处于复位窗口（DOWN） | 稍等重试；或用分片脚本自动重连 |
| `fh_loader` 报 `There is a chance your target is in SAHARA mode!!` | firehose 没跑起来/已复位 | 重新执行步骤 1，紧接着执行步骤 2 |
| 刷到 6%~50% 掉线 | Sahara 超时复位 / 供电波动 | 改分片重试；`--maxpayloadsizeinbytes=524288`；用主板后置 USB 口、短粗线、独立供电 |
| `TARGET SAID: Can't decode attribute skip_bad_block` | fh_loader(2019) 与 firehose(2023) 的 NAND 属性不完全匹配 | 无害告警，可继续；优先保证大文件能过 |
| `XML not formed correctly. Expected a < character at loc 0` | 读到的其实是 Sahara 二进制 hello（`01 00 00 00`）→ 设备已复位 | 重连重试 |
| `ERROR: 3. TAG not found or recognized` | 同上，设备不在 Firehose | 同上 |
| ADB/AT 都正常但 `+CPIN?` 报 10 | 没插卡或卡座接触不良 | 见第九节 |
| 模块刷完不枚举 | 引导链写入但系统不完整 | 断电重启，等回落 9008；或短接触点 |

---

## 七、恢复后的实测状态

```
VID:PID        05C6:9008  →  2C7C:0800
AT Port        COM7（模式 39 下）
ATI            Quectel / RM500Q-GL / RM500QGLABR13A03M4G
ADB            Linux sdxprairie 4.14.206 armv7l
CPIN           插卡后 +CPIN: READY
```

---

## 八、附：常用 AT（RM500Q / Quectel）

```at
AT+CGSN                  IMEI
AT+CPIN?                 SIM 状态（10=无卡，READY=就绪）
AT+QINISTAT              SIM 初始化位图（7=完成）
AT+QSIMSTAT?             第二参数=是否插入
AT+QCCID                 ICCID
AT+CSQ                   信号（99,99=无信号）
AT+QCSQ                  各制式信号强度
AT+QENG="servingcell"    服务小区详情
AT+CGDCONT?              PDP/APN
AT+CFUN=1,1              重启（重新枚举）
AT+QUIMSLOT? / =1|2      双卡槽切换（切换会重启）
AT+QSIMDET? / =<使能>,<极性>  SIM 热插拔检测（改完必须重启才生效）
```

---

## 九、附：SIM 不被识别的排查顺序

本次实测：`+CPIN?` 恒为 `10`、`QINISTAT=0`、`QCCID` 报 `13`。

1. 两个卡槽都试（`AT+QUIMSLOT=2` 再重启）
2. `QSIMDET` 两种极性都试（`1,0` / `1,1`，**改完必须 `AT+CFUN=1,1`**，排查完记得恢复 `0,1`）
3. 排除 eSIM 模式（`AT+QESIM?`，不支持会报 ERROR）
4. 以上都无效 → 物理层：卡套接触不良（nano 卡 + micro 卡套最常见）、插卡方向/到位、金手指氧化、
   换一张确定可用的卡、卡座虚焊。
