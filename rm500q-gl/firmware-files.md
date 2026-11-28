# RM500Q-GL 固件包里哪些文件是必需的

以 `RM500Q-GL.zip`（818 MB，固件版本 `RM500QGLABR13A03M4G_01.203.01.203`）为例。
**刷写只需要约 195 MB**，QFlash 工具本体和固件可以分开解压。

## 一、目录结构

```
RM500Q-GL/
├── QFlash_V8.0_CN/QFlash_V8.0/
│   ├── QFlash_V8.0.exe              ← 图形界面（可选，本流程用不到）
│   ├── QCMM/CH1/                    ← 高通工具链（必需，只解这部分就够）
│   │   ├── QSaharaServer.exe        ← Sahara 握手 + 送 firehose
│   │   ├── fh_loader.exe            ← Firehose 刷写
│   │   ├── fh_loader_SA52X.exe      ← 其它平台变体
│   │   ├── QModeSwitch.exe
│   │   └── bin/                     ← QFlash 自身的依赖
│   ├── MainConfig.ini               ← QFlash 上次运行的配置（可参考 Device_Type 等）
│   └── bootloader.ini
└── RM500QGLABR13A03M4G_01.203.01.203/
    ├── md5.txt                      ← 校验清单（格式 FILE:\路径:MD5）
    ├── contents.xml
    ├── Quectel_RM500Q-GL-AB_Firmware_Release_Notes_V1303_*.pdf
    └── update/                      ← 固件本体（195 MB）
        ├── firehose/                ← 刷写引导与分区表（必需）
        ├── *.mbn / *.elf / *.ubi / *.img  ← 各分区镜像
        └── partition_nand.xml
```

> QFlash 全量解压约 **986 MB**，但刷写只用 `QCMM/CH1` 下几个 exe，约 **2 MB**。

## 二、必需文件清单

### firehose 目录（缺一不可）

| 文件 | 大小 | 作用 |
|---|---|---|
| `prog_firehose_sdx55.mbn` | 276 KB | SDX55 引导器，Sahara `-s 13:` 的主角 |
| `rawprogram_nand_p4K_b256K_update.xml` | 6.6 KB | 分区表：每个分区的起始扇区/大小/镜像文件名 |
| `patch_p4K_b256K.xml` | 740 B | 刷完后的补丁（MIBIB 块数上限 + CRC32） |
| `partition_complete_p4K_b256K.mbn` | 16 KB | 分区表镜像（刷到扇区 640） |

### 分区镜像（update 目录，共 195 MB）

| 文件 | 大小 | 分区作用 |
|---|---|---|
| `sbl1.mbn` | 598 KB | 二级引导（**最关键**，写了它设备才开始尝试启动） |
| `tz.mbn` | 918 KB | TrustZone |
| `devcfg.mbn` | 43 KB | 设备配置 |
| `apdp.mbn` | 14 KB | 调试策略 |
| `xbl_cfg.elf` | 66 KB | XBL 配置 |
| `multi_image.mbn` | 13 KB | 多镜像签名 |
| `hyp.mbn` | 84 KB | Hypervisor |
| `abl.elf` | 176 KB | Android Bootloader |
| `uefi.elf` | 1.2 MB | UEFI |
| `tools.fv` | 393 KB | UEFI 工具 |
| `aop.mbn` | 155 KB | Always-On Processor |
| `ipa_fws.elf` | 54 KB | IPA 固件 |
| `partition.mbn` | 828 B | 分区定义 |
| `sdxprairie-boot.img` | 10 MB | 内核（刷两次：A/B 两份） |
| **`NON-HLOS.ubi`** | **81 MB** | **基带固件（没它没信号）** |
| `sdxprairie-recoveryfs.ubi` | 14 MB | Recovery 根文件系统 |
| `sdxprairie-sysfs.ubi` | **84 MB** | 主根文件系统 |
| `usrdata.ubi` | 3.9 MB | 用户数据 |
| `oemdata.ubi` | 3.9 MB | OEM 数据 |
| `sec.dat` | 80 B | 安全数据 |

**三个最大的文件（NON-HLOS / sysfs / usrdata）就是整包刷写最容易掉线的元凶。**

### 不需要的

- `QFlash_V8.0.exe` 及其 Qt/ICU 依赖（~980 MB 中的绝大部分）
- `upgrade/targetfiles.zip`（OTA 升级用，EDL 刷写不需要；md5.txt 里会显示 MISS）
- 其它平台的工具目录：`ASR/`、`Altair/`、`MTK/`、`STM32/`、`LC76G/`、`EFlashTool/` 等

## 三、解压脚本（只取刷写需要的部分）

```python
import os, zipfile

SRC = r"C:\Users\Administrator\Downloads\RM500Q-GL.zip"
OUT = r"C:\Users\Administrator\Downloads\RM500Q-GL-fw"
FW_PREFIX = "RM500Q-GL/RM500QGLABR13A03M4G_01.203.01.203/"

z = zipfile.ZipFile(SRC)
n = 0
for name in z.namelist():
    if not name.startswith(FW_PREFIX) or name.endswith("/"):
        continue
    dst = os.path.join(OUT, name[len(FW_PREFIX):].replace("/", os.sep))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with z.open(name) as s, open(dst, "wb") as f:
        while True:
            b = s.read(1 << 20)
            if not b:
                break
            f.write(b)
    n += 1
print("extracted", n, "files")
```

解出 **29 个文件 / 195 MB**。

同理取工具（约 2 MB 的关键 exe，或整个 QCMM 目录 75 MB）：

```python
QC_PREFIX = "RM500Q-GL/QFlash_V8.0_CN/QFlash_V8.0/QCMM/"
OUT2 = r"C:\Users\Administrator\Downloads\QFlash"
for name in z.namelist():
    if not name.startswith(QC_PREFIX) or name.endswith("/"):
        continue
    dst = os.path.join(OUT2, "QCMM", name[len(QC_PREFIX):].replace("/", os.sep))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with z.open(name) as s, open(dst, "wb") as f:
        while True:
            b = s.read(1 << 20)
            if not b:
                break
            f.write(b)
```

## 四、分区布局（来自 rawprogram XML）

NAND，页 4 KB / 块 256 KB，共 `NUM_PARTITION_SECTORS = 131072` 个扇区（512 MB）：

| 起始扇区 | 扇区数 | 内容 |
|---|---|---|
| 0 | 640 | sbl1 |
| 640 | 256 | 分区表（partition_complete） |
| 8704 | 512 | tz |
| 9216 | 320 | devcfg |
| 9856 | 320 | apdp |
| 10176 | 320 | xbl_cfg |
| 10496 | 320 | multi_image |
| 10816 | 320 | aop |
| 11136 | 320 | hyp |
| 11456 | 320 | abl |
| 11776 | 640 | uefi |
| 12416 | 320 | tools.fv |
| 13696 | 3584 | boot.img (A) |
| 17280 | 3584 | boot.img (B) |
| 27456 | 28928 | NON-HLOS.ubi |
| 56384 | 5120 | recoveryfs.ubi |
| 61504 | 41216 | usrdata.ubi |
| 102720 | 28352 | sysfs.ubi |
