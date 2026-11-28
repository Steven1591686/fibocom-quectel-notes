#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
RM500Q-GL 只重试指定分区的刷写脚本

适用场景
--------
flash_rm500q.py 跑完后仍有个别大分区没写进去（典型：NON-HLOS.ubi 81MB、
sdxprairie-sysfs.ubi 84MB）。本脚本只针对这些文件名重试，并对 payload 做
递减（512KB -> 256KB -> 128KB），提高长文件成功率。

用法
----
    python retry_ops.py                                  # 用 TARGETS 默认列表
    python retry_ops.py NON-HLOS.ubi aop.mbn             # 指定文件名（支持子串匹配）
"""

import os
import re
import subprocess
import sys
import tempfile
import time

# ----------------------------------------------------------------------------
# CONFIG —— 与 flash_rm500q.py 保持一致
# ----------------------------------------------------------------------------
CH1    = r"C:\path\to\QFlash\QCMM\CH1"
FW     = r"C:\path\to\RM500Q-GL-fw\update"
FIRE   = os.path.join(FW, "firehose")
LOADER = os.path.join(FIRE, "prog_firehose_sdx55.mbn")
RAW    = os.path.join(FIRE, "rawprogram_nand_p4K_b256K_update.xml")
COM    = 4

# 默认要重试的分区（按文件名子串匹配）
TARGETS = ["NON-HLOS.ubi", "sdxprairie-sysfs.ubi", "aop.mbn"]
PAYLOADS = [524288, 262144, 131072]   # 依次尝试，越小越稳
MAXTRY_PER_PAYLOAD = 4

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
    rc, out = run([SAHARA, "-u", str(COM), "-s", f"13:{LOADER}", "-v", "1"], 60)
    return "SUCCESS" in out or "Successfully uploaded" in out or "already" in out.lower()


def flash(xml_path, payload):
    rc, out = run([FH, f"--port={PORT}", f"--sendxml={xml_path}",
                   f"--search_path={FIRE}", "--memoryname=nand", "--noprompt",
                   "--showpercentagecomplete", "--zlpawarehost=1",
                   f"--maxpayloadsizeinbytes={payload}", "--verbose"], 600)
    ok = "Finished Successfully" in out
    if "ERROR:" in out.upper():
        ok = False
    return ok, out


def main():
    targets = sys.argv[1:] or TARGETS
    text = open(RAW, encoding="utf-8", errors="replace").read()
    ops = re.findall(r"<((?:program|erase)\b[^>]*/>)", text)

    picked = []
    for idx, op in enumerate(ops, 1):
        if any(t.lower() in op.lower() for t in targets):
            picked.append((idx, op))

    if not picked:
        sys.exit(f"[错误] 在 rawprogram 里没找到匹配 {targets} 的操作")

    print("待重试：")
    for idx, op in picked:
        name = re.search(r'filename="([^"]+)"', op)
        print(f"  [{idx}] {name.group(1) if name else '?'}")
    sys.stdout.flush()

    tmpdir = tempfile.mkdtemp(prefix="rm500q_retry_")
    results = []

    for idx, op in picked:
        name = re.search(r'filename="([^"]+)"', op)
        name = name.group(1) if name else f"op{idx}"
        xml = f'<?xml version="1.0" ?>\n<data>\n  <{op}\n</data>\n'
        path = os.path.join(tmpdir, f"op{idx:03d}.xml")
        with open(path, "w", encoding="utf-8") as f:
            f.write(xml)

        done = False
        for payload in PAYLOADS:
            for attempt in range(1, MAXTRY_PER_PAYLOAD + 1):
                if not sahara():
                    time.sleep(1.5)
                    continue
                ok, out = flash(path, payload)
                if ok:
                    done = True
                    break
                time.sleep(1.2)
            if done:
                break

        print(f"[{idx}] {name}: {'OK' if done else 'FAIL'}")
        sys.stdout.flush()
        results.append((name, done))

    bad = [n for n, ok in results if not ok]
    print(f"\n完成：成功 {len(results) - len(bad)}/{len(results)}")
    if bad:
        print("仍失败：", bad)
        print("建议：换 USB 口/线、加独立供电后重跑本脚本；大文件失败多为供电或链路抖动。")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
