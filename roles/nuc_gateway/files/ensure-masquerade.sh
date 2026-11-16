#!/bin/sh
set -eu

# Add only the reviewed rule if absent. Preserve UFW and libvirt tables.
if ! /usr/sbin/iptables -w 10 -t nat -C POSTROUTING \
    -s 10.0.0.0/16 -o enx6c6e072e714e -j MASQUERADE 2>/dev/null; then
    /usr/sbin/iptables -w 10 -t nat -A POSTROUTING \
        -s 10.0.0.0/16 -o enx6c6e072e714e -j MASQUERADE
fi
