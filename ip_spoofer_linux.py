#!/usr/bin/env python3
# ip_changer_linux.py
# Linux IPv4 Address Changer GUI (Kali/Parrot/Debian/Ubuntu compatible)
# Author: (yours)
# Requires: python3, tkinter (python3-tk). Optional: dhclient.

import os
import re
import subprocess
import threading
import time
import random
import shutil
import sys
import ipaddress
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox

APP_TITLE = "Linux IPv4 Address Changer (Kali/Parrot Friendly)"

def is_root():
    try:
        return os.geteuid() == 0
    except AttributeError:
        return False

def run_cmd(cmd, capture=True):
    """Run command list or string. Return (returncode, stdout, stderr)."""
    try:
        if isinstance(cmd, str):
            proc = subprocess.run(cmd, shell=True, capture_output=capture, text=True, check=False)
        else:
            proc = subprocess.run(cmd, capture_output=capture, text=True, check=False)
        return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()
    except Exception as e:
        return 255, "", str(e)

def list_interfaces():
    """Return list of (ifname, ip4) using `ip -o -4 addr show` parsing."""
    code, out, err = run_cmd(["ip", "-o", "addr", "show"])
    if code != 0:
        return []
    ifs = {}
    for line in out.splitlines():
        # sample: "2: eth0    inet 192.168.1.10/24 brd 192.168.1.255 scope global eth0\..."
        m = re.match(r'^\d+:\s+([^:]+).*inet\s+([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+/[0-9]+)', line)
        if m:
            name = m.group(1)
            ip_cidr = m.group(2)
            if name != "lo":
                ifs.setdefault(name, ip_cidr)
    # also include interfaces that have no IPv4 by listing `ip -o link`
    code2, out2, err2 = run_cmd(["ip", "-o", "link", "show"])
    if code2 == 0:
        for line in out2.splitlines():
            m2 = re.match(r'^\d+:\s+([^:]+):', line)
            if m2:
                name = m2.group(1)
                if name != "lo" and name not in ifs:
                    ifs[name] = None
    return [(k, ifs[k]) for k in sorted(ifs.keys())]

def parse_cidr(cidr_str):
    """Return ipaddress.IPv4Interface or raise."""
    return ipaddress.IPv4Interface(cidr_str)

def random_private_ipv4():
    """Return a random private IPv4 with /24 by default (string 'x.x.x.x/24')."""
    choice = random.choice([0,1,2])
    if choice == 0:
        # 10.0.0.0/8
        a = 10
        b = random.randint(0,255)
        c = random.randint(1,254)
        d = random.randint(1,254)
    elif choice == 1:
        # 172.16.0.0 - 172.31.255.255 (/12)
        a = 172
        b = random.randint(16,31)
        c = random.randint(0,255)
        d = random.randint(1,254)
    else:
        # 192.168.0.0/16
        a = 192
        b = 168
        c = random.randint(0,255)
        d = random.randint(1,254)
    return f"{a}.{b}.{c}.{d}/24"

def ip_and_mask_from_cidr(cidr):
    iface = parse_cidr(cidr)
    return str(iface.ip), iface.network.prefixlen

class IpChangerApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("860x560")
        self.dhclient_found = shutil.which("dhclient") is not None or shutil.which("dhcpcd") is not None
        self.is_root = is_root()
        self.stop_event = threading.Event()
        self.auto_thread = None

        # UI
        self.style = ttk.Style(self.root)
        try:
            self.style.theme_use('clam')
        except:
            pass

        main = ttk.Frame(self.root, padding=10)
        main.pack(fill=tk.BOTH, expand=True)

        top = ttk.LabelFrame(main, text="1) Select Interface", padding=8)
        top.pack(fill=tk.X, pady=6)
        self.iface_combo = ttk.Combobox(top, state='readonly', width=60)
        self.iface_combo.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=5)
        ttk.Button(top, text="Refresh", command=self.load_ifaces).pack(side=tk.LEFT, padx=5)
        ttk.Button(top, text="Show Current IP", command=self.show_current_ip).pack(side=tk.LEFT, padx=5)

        manual = ttk.LabelFrame(main, text="2) Manual Change / DHCP", padding=8)
        manual.pack(fill=tk.X, pady=6)
        ttk.Label(manual, text="IP/CIDR (e.g. 192.168.1.50/24):").pack(side=tk.LEFT, padx=5)
        self.ip_entry = ttk.Entry(manual, width=28)
        self.ip_entry.pack(side=tk.LEFT, padx=5)
        ttk.Button(manual, text="Apply Static Now", command=self.manual_change).pack(side=tk.LEFT, padx=5)
        ttk.Button(manual, text="Random Private /24", command=self.fill_random).pack(side=tk.LEFT, padx=5)
        ttk.Separator(manual, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=6)
        self.dhcp_var = tk.BooleanVar(value=False)
        self.chk_dhcp = ttk.Checkbutton(manual, text=f"Use DHCP (dhclient found: {self.dhclient_found})", variable=self.dhcp_var)
        self.chk_dhcp.pack(side=tk.LEFT, padx=5)
        ttk.Button(manual, text="Apply DHCP Now", command=self.apply_dhcp_now).pack(side=tk.LEFT, padx=5)

        gw_frame = ttk.Frame(main)
        gw_frame.pack(fill=tk.X, pady=4)
        ttk.Label(gw_frame, text="Gateway (optional):").pack(side=tk.LEFT, padx=5)
        self.gw_entry = ttk.Entry(gw_frame, width=28)
        self.gw_entry.pack(side=tk.LEFT, padx=5)

        auto = ttk.LabelFrame(main, text="3) Automatic Change", padding=8)
        auto.pack(fill=tk.X, pady=6)
        ttk.Label(auto, text="Every (minutes):").pack(side=tk.LEFT, padx=5)
        self.interval_entry = ttk.Entry(auto, width=10)
        self.interval_entry.pack(side=tk.LEFT, padx=5)
        self.auto_start_btn = ttk.Button(auto, text="Start Auto", command=self.start_auto)
        self.auto_start_btn.pack(side=tk.LEFT, padx=5)
        self.auto_stop_btn = ttk.Button(auto, text="Stop Auto", command=self.stop_auto, state=tk.DISABLED)
        self.auto_stop_btn.pack(side=tk.LEFT, padx=5)

        options = ttk.LabelFrame(main, text="Options", padding=8)
        options.pack(fill=tk.X, pady=6)
        self.dryrun_var = tk.BooleanVar(value=not self.is_root)
        self.chk_dryrun = ttk.Checkbutton(options, text="Dry run / Mock mode (don't change system) - useful if not root", variable=self.dryrun_var)
        self.chk_dryrun.pack(side=tk.LEFT, padx=5)
        self.flush_routes_var = tk.BooleanVar(value=True)
        self.chk_flush = ttk.Checkbutton(options, text="Replace default route with provided gateway when setting static", variable=self.flush_routes_var)
        self.chk_flush.pack(side=tk.LEFT, padx=5)

        log_frame = ttk.LabelFrame(main, text="Logs", padding=8)
        log_frame.pack(fill=tk.BOTH, expand=True, pady=6)
        self.logbox = scrolledtext.ScrolledText(log_frame, wrap=tk.WORD, height=14)
        self.logbox.pack(fill=tk.BOTH, expand=True)

        # initial load
        self.load_ifaces()
        self.log(f"dhclient/dhcpcd available: {self.dhclient_found}. Running as root: {self.is_root}. If not root, enable Dry run to avoid errors.")
        if not self.is_root:
            messagebox.showwarning(APP_TITLE, "Not running as root. Tool will default to Dry run. Run with sudo to change IPs.")

    # UI helpers
    def log(self, message):
        ts = time.strftime("%H:%M:%S")
        self.logbox.insert(tk.END, f"[{ts}] {message}\n")
        self.logbox.see(tk.END)
        self.root.update_idletasks()

    def load_ifaces(self):
        self.log("Loading interfaces...")
        ifs = list_interfaces()
        if not ifs:
            self.log("No interfaces found or `ip` command failed.")
            self.iface_combo['values'] = []
            return
        display = []
        self.iface_map = {}
        for name, ip in ifs:
            label = f"{name}    [{ip if ip else 'no-ip'}]"
            display.append(label)
            self.iface_map[label] = name
        self.iface_combo['values'] = display
        if display:
            self.iface_combo.current(0)
            self.log(f"Found {len(display)} interfaces.")
        else:
            self.log("No usable interfaces found.")

    def get_selected_iface(self):
        txt = self.iface_combo.get()
        if not txt:
            return None
        try:
            return self.iface_map.get(txt, txt.split()[0])
        except Exception:
            return txt.split()[0]

    def show_current_ip(self):
        iface = self.get_selected_iface()
        if not iface:
            self.log("Select an interface first.")
            return
        code, out, err = run_cmd(["ip", "-o", "-4", "addr", "show", iface])
        if code != 0:
            self.log(f"Failed to read interface {iface}: {err or out}")
            return
        if out.strip() == "":
            self.log(f"{iface} has no IPv4 address assigned.")
            return
        m = re.search(r'inet\s+([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+/[0-9]+)', out)
        if m:
            self.log(f"{iface} current IPv4: {m.group(1)}")
        else:
            self.log(f"Could not parse IPv4 for {iface}. Output: {out}")

    def fill_random(self):
        cidr = random_private_ipv4()
        self.ip_entry.delete(0, tk.END)
        self.ip_entry.insert(0, cidr)

    # Core actions
    def manual_change(self):
        iface = self.get_selected_iface()
        if not iface:
            self.log("Select an interface first.")
            return
        if self.dhcp_var.get():
            # user chose DHCP via the checkbox, route to apply_dhcp_now
            self.apply_dhcp_now()
            return
        cidr_raw = self.ip_entry.get().strip()
        if not cidr_raw:
            self.log("Enter an IP/CIDR like 192.168.1.50/24 or use Random.")
            return
        # validate
        try:
            iface_obj = parse_cidr(cidr_raw)
        except Exception as e:
            self.log(f"Invalid IP/CIDR: {e}")
            return
        gw = self.gw_entry.get().strip()
        threading.Thread(target=self._apply_static, args=(iface, str(iface_obj), gw), daemon=True).start()

    def _apply_static(self, iface, cidr_str, gateway):
        dryrun = self.dryrun_var.get()
        self.log(f"Applying static IP {cidr_str} to {iface} (dryrun={dryrun})")
        if dryrun:
            self.log(f"(Dry run) Would: ip addr flush dev {iface}; ip addr add {cidr_str} dev {iface}; ip link set {iface} up")
            if gateway:
                self.log(f"(Dry run) Would: ip route replace default via {gateway} dev {iface}")
            return

        # bring up interface first (some systems require)
        code, out, err = run_cmd(["ip", "link", "set", iface, "up"])
        if code != 0:
            self.log(f"Failed to bring up {iface}: {err or out}")
            # continue anyway

        # flush IPv4 addresses on interface
        code, out, err = run_cmd(["ip", "addr", "flush", "dev", iface])
        if code != 0:
            # still continue; sometimes flush returns non-zero if nothing to flush
            self.log(f"ip addr flush returned: {err or out}")

        # add new address
        code, out, err = run_cmd(["ip", "addr", "add", cidr_str, "dev", iface])
        if code != 0:
            self.log(f"Failed to add address {cidr_str} on {iface}: {err or out}")
            return

        # bring up (again)
        code, out, err = run_cmd(["ip", "link", "set", iface, "up"])
        if code != 0:
            self.log(f"Warning: ip link set up returned: {err or out}")

        # set gateway if provided
        if gateway:
            try:
                # validate gateway
                ipaddress.IPv4Address(gateway)
                if self.flush_routes_var.get():
                    code, out, err = run_cmd(["ip", "route", "replace", "default", "via", gateway, "dev", iface])
                else:
                    code, out, err = run_cmd(["ip", "route", "add", "default", "via", gateway, "dev", iface])
                if code != 0:
                    self.log(f"Failed to set default route via {gateway}: {err or out}")
                else:
                    self.log(f"Default route set via {gateway}.")
            except Exception as e:
                self.log(f"Invalid gateway IP: {e}")

        # small delay then verify
        time.sleep(1)
        self.show_current_ip()
        self.log(f"IP {cidr_str} applied to {iface}.")

    def apply_dhcp_now(self):
        iface = self.get_selected_iface()
        if not iface:
            self.log("Select an interface first.")
            return
        dryrun = self.dryrun_var.get()
        dhclient_bin = shutil.which("dhclient") or shutil.which("dhcpcd")
        if not dhclient_bin:
            self.log("No dhclient/dhcpcd found on system. Cannot request DHCP.")
            return
        self.log(f"Requesting DHCP on {iface} using {dhclient_bin} (dryrun={dryrun})")
        if dryrun:
            self.log(f"(Dry run) Would: {dhclient_bin} -v {iface}")
            return

        # release any previous lease (best-effort)
        if os.path.basename(dhclient_bin) == "dhclient":
            run_cmd([dhclient_bin, "-r", iface])
            code, out, err = run_cmd([dhclient_bin, iface])
        else:
            # dhcpcd usage
            code, out, err = run_cmd([dhclient_bin, iface])
        if code != 0:
            self.log(f"DHCP client returned error: {err or out}")
        else:
            self.log(f"DHCP requested for {iface}: {out}")
            time.sleep(1)
            self.show_current_ip()

    # Auto-change worker
    def auto_worker(self, iface, interval_seconds):
        self.log("Auto-change worker started.")
        while not self.stop_event.is_set():
            if self.dhcp_var.get():
                self.log(f"Auto: requesting DHCP on {iface}")
                self.apply_dhcp_now()
            else:
                cidr = random_private_ipv4()
                self.log(f"Auto: changing {iface} -> {cidr}")
                self._apply_static(iface, cidr, "")
            # wait with stop check
            waited = 0
            while waited < interval_seconds:
                if self.stop_event.wait(1.0):
                    break
                waited += 1
        self.log("Auto-change worker stopped.")
        self.root.after(0, lambda: (self.auto_start_btn.config(state=tk.NORMAL), self.auto_stop_btn.config(state=tk.DISABLED)))

    def start_auto(self):
        iface = self.get_selected_iface()
        if not iface:
            self.log("Select an interface first.")
            return
        im = self.interval_entry.get().strip()
        try:
            minutes = int(im)
            if minutes <= 0:
                raise ValueError
        except Exception:
            self.log("Invalid interval. Enter positive integer minutes.")
            return
        interval_seconds = minutes * 60
        self.stop_event.clear()
        self.auto_start_btn.config(state=tk.DISABLED)
        self.auto_stop_btn.config(state=tk.NORMAL)
        self.auto_thread = threading.Thread(target=self.auto_worker, args=(iface, interval_seconds), daemon=True)
        self.auto_thread.start()

    def stop_auto(self):
        self.stop_event.set()
        self.log("Stop signal sent to auto worker.")
        self.auto_start_btn.config(state=tk.NORMAL)
        self.auto_stop_btn.config(state=tk.DISABLED)

def main():
    # check tkinter availability
    try:
        root = tk.Tk()
    except Exception as e:
        print("Tkinter not available or cannot start GUI:", e)
        sys.exit(1)

    app = IpChangerApp(root)
    root.mainloop()

if __name__ == "__main__":
    main()
