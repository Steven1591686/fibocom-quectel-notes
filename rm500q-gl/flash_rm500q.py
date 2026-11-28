#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
RM500Q-GL 分片重试刷写脚本（高通 SDX55 / Firehose / NAND）

背景
----
模块在 EDL(9008) 模式下，Sahara 等待主机握手约 15 秒无果就会复位重启，导致整包刷写
在 6%~50% 之间随机掉线。本脚本把 rawprogram XML 拆成"一个操作一次会话"：
每次先跑 QSaharaServer 送 firehose，再跑 fh_loader 执行单个 <erase>/<program>，
失败自动重连重试，从而把 37 个分区操作逐个啃下来。

用法
----
1. 按实际情况改下面 CONFIG 区（工具目录、固件目录、COM 口）。
2. 设备处于 9008，执行：
       python flash_rm500q.py
3. 可选：执行前先用 md5.txt 校验固件完整性（见 firmware-files.md）。

注意
----
* fh_loader 的成功标志是输出 "Finished Successfully"，而不是退出码。
* XML 里的镜像路径是 `..\\xxx.mbn`，所以 --search_path 要指向 firehose 目录。
* 本脚本只刷 rawprogram 里的操作；刷完后会尝试再执行 patch XML。
"""

import os
import re
import subprocess
import sys
import tempfile
import time

# ----------------------------------------------------------------------------
# CONFIG
# ----------------------------------------------------------------------------
CH1    = r"C:\path\to\QFlash\QCMM\CH1"                    # QSaharaServer.exe / fh_loader.exe 所在
FW     = r"C:\path\to\RM500Q-GL-fw\update"                # 固件 update 目录
FIRE   = os.path.join(FW, "firehose")
LOADER = os.path.join(FIRE, "prog_firehose_sdx55.mbn")
RAW    = os.path.join(FIRE, "rawprogram_nand_p4K_b256K_update.xml")
PATCH  = os.path.join(FIRE, "patch_p4K_b256K.xml")
COM    = 4                                               # \\.\COM4
PAYLOAD = 524288                                         # maxpayloadsizeinbytes
MAXTRY  = 6                                              # 每个操作最多重试次数
TIMEOUT_SAHARA = 60
TIMEOUT_FLASH  = 600

SAHARA = os.path.join(CH1, "QSaharaServer.exe")
FH     = os.path.join(CH1, "fh_loader.exe")
PORT   = rf"\\.\COM{COM}"


def run(cmd, timeout):
    try:
        p = subprocess.run(cmd, cwd=CH1, capture_output=True, text=True,
                           errors="replace", timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "[TIMEOUT]"


def sahara():
    """送 firehose。成功标志：SUCCESS / Successfully uploaded"""
    rc, out = run([SAHARA, "-u", str(COM), "-s", f"13:{LOADER}", "-v", "1"],
                  TIMEOUT_SAHARA)
    if "SUCCESS" in out or "Successfully uploaded" in out:
        return True
    # 设备若已在 firehose，Sahara 会失败但可以直接继续
    return "already" in out.lower()


def flash_xml(path, timeout=TIMEOUT_FLASH):
    rc, out = run([FH, f"--port={PORT}", f"--sendxml={path}",
                   f"--search_path={FIRE}", "--memoryname=nand", "--noprompt",
                   "--showpercentagecomplete", "--zlpawarehost=1",
                   f"--maxpayloadsizeinbytes={PAYLOAD}", "--verbose"], timeout)
    ok = "Finished Successfully" in out
    if "ERROR:" in out.upper():
        ok = False
    return ok, out


def split_ops(xml_path):
    """按出现顺序取出所有 <erase .../> 和 <program .../> 标签（自闭合）"""
    text = open(xml_path, encoding="utf-8", errors="replace").read()
    return re.findall(r"<((?:erase|program)\b[^>]*/>)", text)


def label_of(op):
    m = re.search(r'filename="([^"]+)"', op)
    if m:
        return m.group(1)
    m = re.search(r'start_sector="(\d+)"', op)
    return f"@sector {m.group(1)}" if m else "?"


def main():
    for p in (CH1, FIRE, LOADER, RAW):
        if not os.path.exists(p):
            sys.exit(f"[错误] 路径不存在: {p}")

    ops = split_ops(RAW)
    if not ops:
        sys.exit("[错误] rawprogram XML 里没解析到 erase/program 操作")
    print(f"共 {len(ops)} 个操作（erase/program），COM=COM{COM}")
    sys.stdout.flush()

    tmpdir = tempfile.mkdtemp(prefix="rm500q_ops_")
    fails = []

    for idx, op in enumerate(ops, 1):
        kind = "erase" if op.startswith("erase") else "program"
        name = label_of(op)

        # 每个操作包一层最小的 <data> 根节点
        xml = f'<?xml version="1.0" ?>\n<data>\n  <{op}\n</data>\n'
        path = os.path.join(tmpdir, f"op{idx:03d}.xml")
        with open(path, "w", encoding="utf-8") as f:
            f.write(xml)

        done = False
        last = ""
        for attempt in range(1, MAXTRY + 1):
            if not sahara():
                time.sleep(1.5)
                continue
            ok, last = flash_xml(path)
            if ok:
                done = True
                break
            time.sleep(1.2)

        print(f"[{idx:2d}/{len(ops)}] {'OK  ' if done else 'FAIL'} {kind:7s} {name}")
        sys.stdout.flush()
        if not done:
            fails.append((idx, kind, name))
            tail = [l for l in last.splitlines() if "CHANNEL DATA" not in l and l.strip()][-6:]
            if tail:
                print("     -> " + " | ".join(t[:120] for t in tail))

    # patch（只在不缺分区时做，避免半成品状态被补丁）
    if not fails:
        print("--- 执行 patch ---")
        ok = False
        for _ in range(MAXTRY):
            if not sahara():
                time.sleep(1.5)
                continue
            ok, out = flash_xml(PATCH, timeout=180)
            if ok:
                break
            time.sleep(1.2)
        print("patch:", "OK" if ok else "FAIL")
    else:
        print("有分区未写成，跳过 patch。建议先用 retry_ops.py 补齐失败项。")

    print(f"\n结果：成功 {len(ops) - len(fails)}/{len(ops)}，失败 {len(fails)}")
    for f in fails:
        print("  FAIL", f)
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
