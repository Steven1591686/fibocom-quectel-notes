#!/bin/sh
# 给 6677 WebUI 后台下发 DHCP（tether 网桥 = 192.168.225.1/24）
#
# 模组默认只有网关地址、没有 DHCP 服务，所以电脑必须手动配静态 IP 才能进后台。
# 本脚本在 tether 上起 dnsmasq 提供 DHCP，电脑设成"自动获取 IP"即可。
#
# 关闭：touch /home/root/dhcp.off
# 日志：/tmp/dhcp.log、/tmp/dnsmasq-net.log
# 租约：/tmp/dnsmasq-net.leases

LOG=/tmp/dhcp.log

[ -f /home/root/dhcp.off ] && exit 0

# 等 tether 桥拿到 192.168.225.1（最多 40 秒）
i=0
while [ $i -lt 20 ]; do
  ip -4 addr show tether 2>/dev/null | grep -q "192.168.225.1" && break
  i=$((i+1)); sleep 2
done

ip link set tether up 2>/dev/null

# SIPA 承载开关（老固件需要；新固件 tether 网桥已配好，写了也无害）
echo 1 > /proc/net/sfp/enable 2>/dev/null
echo 1 > /proc/net/sfp/tether_scheme 2>/dev/null

# 清掉旧的 dnsmasq
[ -f /tmp/dnsmasq-net.pid ] && kill $(cat /tmp/dnsmasq-net.pid) 2>/dev/null
for p in $(ps | grep "[d]nsmasq" | awk "{print \$1}"); do kill $p 2>/dev/null; done
sleep 1

/usr/bin/dnsmasq --port=0 --no-resolv --interface=tether --bind-interfaces \
  --dhcp-range=192.168.225.100,192.168.225.200,255.255.255.0,12h \
  --dhcp-option=3,192.168.225.1 \
  --dhcp-option=6,223.5.5.5,114.114.114.114 \
  --dhcp-leasefile=/tmp/dnsmasq-net.leases \
  --pid-file=/tmp/dnsmasq-net.pid \
  --log-facility=/tmp/dnsmasq-net.log

echo "dnsmasq procs: $(ps | grep -c "[d]nsmasq")" >> $LOG
exit 0
