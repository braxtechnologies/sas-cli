#!/bin/bash

LOGFILE="/var/log/rtpengine-iptables-cleanup.log"

log() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') [INFO] $1"
    echo "$(date '+%Y-%m-%d %H:%M:%S') [INFO] $1" >> "$LOGFILE"
}

error() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') [ERROR] $1"
    echo "$(date '+%Y-%m-%d %H:%M:%S') [ERROR] $1" >> "$LOGFILE"
}

# Check if iptables exists
if ! command -v iptables &> /dev/null; then
    error "iptables not found. Exiting."
    exit 1
fi

log "Checking for rtpengine rules in iptables..."

# Check if any rtpengine rules exist in the iptables output
if ! iptables -S | grep "rtpengine"; then
    log "No rtpengine rules found in iptables. Exiting."
    exit 0
fi


log "Starting iptables cleanup for rtpengine..."

# Set default FORWARD policy to ACCEPT
iptables -P FORWARD ACCEPT && log "Set FORWARD policy to ACCEPT" || error "Failed to set FORWARD policy"

# Remove INPUT rule pointing to rtpengine chain
iptables -D INPUT -p udp -j rtpengine 2>/dev/null && log "Removed INPUT rule to rtpengine chain" || log "No INPUT rule to rtpengine found or already deleted"

# Remove rule from rtpengine chain
iptables -D rtpengine -p udp -j RTPENGINE --id 0 2>/dev/null && log "Removed rule from rtpengine chain" || log "No rule found in rtpengine chain or already deleted"

# Delete rtpengine chain
iptables -X rtpengine 2>/dev/null && log "Deleted rtpengine chain" || log "rtpengine chain not found or already deleted"

log "iptables cleanup completed."

# Show current iptables rules
log "Current iptables rules:"
iptables -S | tee -a "$LOGFILE"

exit 0