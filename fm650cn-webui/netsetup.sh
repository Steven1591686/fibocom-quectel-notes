#!/bin/sh
# FM650CN 网口配置（早期版本，供参考）
#   目标是 RTL8125 转网口(eth0) -> 网关 192.168.225.1 + 下发 192.168.225.x
#   没有 eth0 时(USB 板): 用厂商 SIPA 数据通道 sipa_usb0
#      !! 绝不能 ifconfig sipa_usb0 down, 否则 SIPA 通道关闭、数据面直接死
#      usb0 只负责 RNDIS 链路(carrier), 不配 IP
#
# 说明：新固件（6677 WebUI）里接口已经合并成一个网桥 `tether`（成员 eth0 + sipa_usb0），
#       那种固件请直接用 dhcp.sh；本脚本适用于没有 tether 网桥的早期固件。
#
# 关闭: touch /home/root/netsetup.off      日志: /tmp/netsetup.log

LOG=/tmp/netsetup.log
log() { echo "[$(date '+%H:%M:%S')] $*" >> $LOG; }

[ -f /home/root/netsetup.off ] && exit 0

GW=192.168.225.1
MASK=255.255.255.0
POOL_FROM=192.168.225.100
POOL_TO=192.168.225.200

# 等 RTL8125 转网口 eth0 出现(最多 20 秒)
i=0
while [ $i -lt 4 ]; do
    [ -e /sys/class/net/eth0 ] && break
    i=$((i+1))
    sleep 5
done

if [ -e /sys/class/net/eth0 ]; then
    PRIMARY=eth0
    log "检测到网口 eth0(RTL8125), 按网口模式配置"
else
    if [ -e /sys/class/net/sipa_usb0 ]; then
        PRIMARY=sipa_usb0
    else
        PRIMARY=usb0
    fi
    log "没有 eth0, 使用 USB 模式: $PRIMARY"
    if [ -e /sys/class/net/usb0 ] && [ "$PRIMARY" != "usb0" ]; then
        ifconfig usb0 0.0.0.0 2>/dev/null
        ifconfig usb0 up 2>/dev/null
        log "usb0 保持 up 作为 RNDIS 链路"
    fi
fi

# 同网段只保留一个 GW 地址(只摘 IP, 不关接口)
for n in eth0 usb0 sipa_usb0 rndis0; do
    [ "$n" = "$PRIMARY" ] && continue
    [ -e /sys/class/net/$n ] || continue
    if ifconfig $n 2>/dev/null | grep -q "$GW"; then
        ifconfig $n 0.0.0.0 2>/dev/null && log "已摘掉 $n 上的 $GW (避免路由冲突)"
    fi
done

ifconfig $PRIMARY $GW netmask $MASK up
log "$PRIMARY = $GW/$MASK"

# SIPA/SFP 转发加速(厂商后台 usb_mode.c 里也是这么开的)
echo 1 > /proc/net/sfp/enable 2>/dev/null
echo 1 > /proc/net/sfp/tether_scheme 2>/dev/null
echo 1 > /proc/sys/net/ipv4/ip_forward 2>/dev/null
log "sfp: enable=$(cat /proc/net/sfp/enable 2>/dev/null) tether_scheme=$(cat /proc/net/sfp/tether_scheme 2>/dev/null)"

# 有 5G 上行口就做 NAT, 让电脑能共享上网
WAN=""
for w in rmnet_data0 rmnet_data1 rmnet0 wwan0; do
    if [ -e /sys/class/net/$w ]; then WAN=$w; break; fi
done
if [ -z "$WAN" ]; then
    WAN=$(ip route 2>/dev/null | grep '^default' | head -n 1 | sed 's/.*dev \([^ ]*\).*/\1/')
    [ "$WAN" = "$PRIMARY" ] && WAN=""
fi
if [ -n "$WAN" ]; then
    iptables -t nat -C POSTROUTING -o $WAN -j MASQUERADE 2>/dev/null || \
        iptables -t nat -A POSTROUTING -o $WAN -j MASQUERADE
    iptables -C FORWARD -i $PRIMARY -j ACCEPT 2>/dev/null || \
        iptables -A FORWARD -i $PRIMARY -j ACCEPT
    iptables -C FORWARD -o $PRIMARY -m state --state RELATED,ESTABLISHED -j ACCEPT 2>/dev/null || \
        iptables -A FORWARD -o $PRIMARY -m state --state RELATED,ESTABLISHED -j ACCEPT
    log "已通过 $WAN 做 NAT, 电脑可共享 5G 上网"
else
    log "当前没有 5G 上行口, 只提供管理页访问(不影响打开后台)"
fi

if [ -f /tmp/dnsmasq-net.pid ]; then
    kill "$(cat /tmp/dnsmasq-net.pid)" 2>/dev/null
    sleep 1
fi

dnsmasq --port=0 --no-resolv --interface=$PRIMARY --bind-interfaces \
        --dhcp-range=$POOL_FROM,$POOL_TO,$MASK,12h \
        --dhcp-option=3,$GW \
        --dhcp-option=6,223.5.5.5,114.114.114.114 \
        --dhcp-leasefile=/tmp/dnsmasq-net.leases \
        --pid-file=/tmp/dnsmasq-net.pid \
        --log-facility=/tmp/dnsmasq-net.log
log "DHCP 已挂到 $PRIMARY: $POOL_FROM - $POOL_TO, 网关 $GW"
log "电脑接入后: 自动获得 192.168.225.x -> http://$GW:6677 (密码 admin)"
exit 0
