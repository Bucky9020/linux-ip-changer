# Linux IPv4 Address Changer

Lightweight GUI tool to change or auto-cycle IPv4 addresses on Linux (Kali / Parrot / Debian / Ubuntu friendly).
Written in Python3 + Tkinter. Uses `ip` and optional `dhclient`/`dhcpcd`.

## Features
- List network interfaces and show current IPv4.
- Apply static IP (IP/CIDR) and optional gateway.
- Request DHCP (dhclient/dhcpcd) if available.
- Random private IPv4 generator (10/8, 172.16/12, 192.168/16).
- Auto-change mode (periodic).
- Dry-run mode if not root.
- Logs visible in GUI.

## Requirements
- Python 3
- tkinter (python3-tk)
- `ip` tool (iproute2) — usually preinstalled
- Optional: `dhclient` or `dhcpcd` to request DHCP

## Usage
1. Run (recommended inside VM or on test machine):  
   ```bash
   sudo python3 ip_changer_linux.py
