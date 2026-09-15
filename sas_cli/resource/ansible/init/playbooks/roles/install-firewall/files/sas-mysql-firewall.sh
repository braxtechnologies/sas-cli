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
# IPv4 AND IPv6: Docker's port mapper runs a separate docker-proxy per
# address family. On an IPv6-capable appliance, sas_mysql's host-mode publish
# can leave `[::]:3306` listening via its own docker-proxy process with
# nothing in ip6tables to match it -- an iptables-only (v4) rule would drop
# non-loopback IPv4 connections while the v6 path accepted them unfiltered.
# This script therefore installs the mirror rule in ip6tables (source
# `::1/128`) using the same INPUT-chain reasoning as the v4 rule above,
# whenever ip6tables is present and the kernel has IPv6 enabled. Two distinct
# v6 failure modes are both survived without aborting this script or failing
# the systemd unit: (1) ip6tables is not installed, or /proc/net/if_inet6 is
# absent (IPv6 genuinely disabled) -- the whole v6 leg is skipped cleanly;
# (2) ip6tables IS present and IPv6 looks enabled, but the rule insert itself
# fails -- observed on hosts where the kernel lacks the ip6_tables/nf_tables
# backing (common on some virtualised hosts) even though the ip6tables
# binary and /proc/net/if_inet6 both exist. That second case is caught
# explicitly below and only warns on stderr; it must NOT be allowed to
# `set -e`-abort the script, because by the time it runs the v4 rule (the
# load-bearing one) has already been applied successfully.
#
# UNVERIFIED on a real appliance: unlike the v4 DOCKER-USER-vs-INPUT
# evidence above, the v6 leg has NOT been confirmed against a live swarm
# with IPv6 enabled. What would confirm it: on an IPv6-capable appliance,
# after `docker stack deploy` publishes sas_mysql, run
# `ss -lntpn | grep 'docker-proxy.*:::3306\|:::3306'` to see whether
# docker-proxy is in fact bound on `:::3306`; if it is, confirm a
# non-loopback IPv6 connection to port 3306 times out with this rule
# installed and succeeds with it removed -- the same method used for the v4
# evidence above.
#
# ufw is removed by this same role (see the "Remove ufw" task) and firewalld
# is not installed on this appliance (setup-firewall is commented out of
# install.yml) -- there is no higher-level firewall front-end to hook this
# into, hence plain iptables/ip6tables rules plus a systemd unit to reassert
# them.
#
# These rules are NOT persisted through any distro firewall-persistence
# package (none is installed here). They are re-applied by
# sas-mysql-firewall.service on every boot (see that unit), which covers a
# reboot and a `systemctl restart docker` (dockerd manages the
# DOCKER*/DOCKER-USER chains and the FORWARD jumps into them; it does not
# touch the INPUT chain, so a plain INPUT rule is unaffected by restarting
# the docker daemon). They do NOT survive someone running `iptables -F
# INPUT` / `ip6tables -F INPUT` (or an equivalent full flush) by hand --
# there is nothing here that watches for that and reinserts the rule; only
# the next boot (or a manual re-run of this script) restores it.
#
# `-w 10` on every invocation: dockerd rewrites its own iptables chains on
# startup, and this unit races dockerd at boot (see the systemd unit's
# Before=docker.service for the ordering fix) -- without `-w`,
# "Another app is currently holding the xtables lock" (exit 4) is a real
# failure mode here, not a hypothetical one.
#
# RESIDUAL RISK: Before=docker.service is ordering only, not a dependency --
# if this script fails (v4 leg) at boot, Docker still starts and still
# publishes 3306 on every interface, unprotected, until the unit's own
# Restart=on-failure retries succeed or an operator intervenes. A hard
# `Requires=` was deliberately not used: that would refuse to boot Docker
# (and the whole SAS stack) over a firewall-script failure, which is worse
# than the exposure it would prevent.
set -e

RULE_V4=(-p tcp --dport 3306 ! -s 127.0.0.0/8 -j DROP)
RULE_V6=(-p tcp --dport 3306 ! -s ::1/128 -j DROP)

if ! iptables -w 10 -C INPUT "${RULE_V4[@]}" 2>/dev/null; then
  iptables -w 10 -I INPUT "${RULE_V4[@]}"
fi

if command -v ip6tables >/dev/null 2>&1 && [ -e /proc/net/if_inet6 ]; then
  if ! ip6tables -w 10 -C INPUT "${RULE_V6[@]}" 2>/dev/null; then
    # Non-fatal by design: must not set -e-abort the script. The v4 rule
    # above has already succeeded by this point and is the load-bearing one;
    # a v6 insert failure (e.g. ip6tables present but the kernel lacks
    # ip6_tables/nf_tables support) should only warn, not take down the unit.
    if ! ip6tables -w 10 -I INPUT "${RULE_V6[@]}" 2>/dev/null; then
      echo "sas-mysql-firewall: failed to insert the IPv6 INPUT rule (ip6tables present and IPv6 looks enabled, but the insert failed -- kernel may be missing ip6_tables/nf_tables support); continuing without IPv6 protection (IPv4 rule already applied)" >&2
    fi
  fi
else
  echo "sas-mysql-firewall: ip6tables unavailable or IPv6 disabled on this host -- skipping the IPv6 leg (IPv4 rule still applied)" >&2
fi
