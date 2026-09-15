#!/bin/bash
# Restricts the licence-activation MariaDB port (3306, published in host mode
# by sas_mysql -- see docker-stack-sas.yml) to loopback only.
#
# Swarm's mode: host port publishing binds every interface; there is no way
# to restrict the bind address through Docker itself (docker-stack-sas.yml's
# `host_ip: 127.0.0.1` on that port is INERT -- Swarm ignores it; see the
# comment there and sas_cli/resource/ansible/migrate/3.14.0/playbooks/roles/
# migrate/tasks/main.yml's "Publish sas_mysql's 3306" task for the verified
# evidence). This script is the actual restriction.
#
# Deliberately targets the INPUT chain, not DOCKER-USER: sas_mysql's port is
# published in mode: host with Docker's default userland-proxy enabled (see
# /etc/docker/daemon.json -- no `userland-proxy: false` is set there), which
# binds 0.0.0.0:3306 directly via a docker-proxy process and hands the
# connection to the container -- the inbound connection is accepted locally
# by docker-proxy, not forwarded through the FORWARD/DOCKER-USER chains at
# all. Verified 2026-09-15 against a live local Docker Engine 29.8.0 swarm:
# an unconditional DROP inserted into DOCKER-USER for a mode: host published
# port matched zero packets and did not block a connection made from a
# genuinely separate network namespace (a container on a different bridge
# network), while the equivalent rule in INPUT matched and blocked it
# (connection timed out), and loopback access kept working throughout.
#
# ufw is removed by this same role (see the "Remove ufw" task) and firewalld
# is not installed on this appliance (setup-firewall is commented out of
# install.yml) -- there is no higher-level firewall front-end to hook this
# into, hence a plain iptables rule plus a systemd unit to reassert it.
#
# This rule is NOT persisted through any distro firewall-persistence package
# (none is installed here). It is re-applied by sas-mysql-firewall.service
# on every boot (see that unit), which covers a reboot and a
# `systemctl restart docker` (dockerd manages the DOCKER*/DOCKER-USER chains
# and the FORWARD jumps into them; it does not touch the INPUT chain, so a
# plain INPUT rule is unaffected by restarting the docker daemon). It does
# NOT survive someone running `iptables -F INPUT` (or an equivalent full
# flush) by hand -- there is nothing here that watches for that and
# reinserts the rule; only the next boot (or a manual re-run of this script)
# restores it.
set -e

RULE=(-p tcp --dport 3306 ! -s 127.0.0.1/32 -j DROP)

if ! iptables -C INPUT "${RULE[@]}" 2>/dev/null; then
  iptables -I INPUT "${RULE[@]}"
fi
