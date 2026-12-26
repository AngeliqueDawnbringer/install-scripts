#!/usr/bin/env python3
"""Read-only production hardening baseline. No secrets, full inspect, or writes."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.@:-]{0,127}")
ID = re.compile(r"[a-f0-9]{64}")
FIELDS = {
    "name": ".Name", "image": ".Config.Image", "user": ".Config.User",
    "privileged": ".HostConfig.Privileged", "readonly": ".HostConfig.ReadonlyRootfs",
    "cap_add": ".HostConfig.CapAdd", "cap_drop": ".HostConfig.CapDrop",
    "security": ".HostConfig.SecurityOpt", "apparmor": ".AppArmorProfile",
    "pid_mode": ".HostConfig.PidMode", "network_mode": ".HostConfig.NetworkMode",
    "memory": ".HostConfig.Memory", "cpus": ".HostConfig.NanoCpus",
    "pids": ".HostConfig.PidsLimit", "running": ".State.Running",
}
TEMPLATE = "{" + ",".join(json.dumps(k)+":{{json "+v+"}}" for k,v in FIELDS.items()) + "}"
UNITS = ("nginx.service", "docker.service", "containerd.service",
         "apparmor.service", "dawn-web-production.service",
         *("dawn-production@"+r+".service" for r in ("api","jeanie","tino","sbom")))
PROPS = ("LoadState", "ActiveState", "User", "DynamicUser", "NoNewPrivileges",
         "PrivateTmp", "ProtectSystem", "ProtectHome", "PrivateDevices",
         "ProtectKernelTunables", "ProtectKernelModules", "ProtectControlGroups",
         "RestrictNamespaces", "RestrictRealtime", "LockPersonality", "UMask",
         "MemoryDenyWriteExecute", "CapabilityBoundingSet", "AppArmorProfile")
CONTROLLERS = (
    ("/etc/dawn-web-production/update.py", "web"),
    *(("/var/lib/dawn-rollout/"+r+"/roll.py",r) for r in ("api","jeanie","tino","sbom")),
)
ENV = {"PATH":"/usr/sbin:/usr/bin:/sbin:/bin", "LANG":"C.UTF-8", "HOME":"/root"}


def run(args):
    p = subprocess.run(args, env=ENV, text=True, capture_output=True, timeout=15, check=True)
    if len(p.stdout) > 262144:
        raise ValueError("output exceeds bound")
    return p.stdout


def group_containers(rows):
    groups = {}
    for row in rows:
        name = row.pop("name").lstrip("/")
        if not SAFE_NAME.fullmatch(name):
            raise ValueError("unexpected container name")
        # No image or tag in policy fingerprint; show role and observed settings.
        image = row.pop("image")
        if type(image) is not str or len(image) > 256 or not re.fullmatch(r"[a-zA-Z0-9._:/@-]+",image):
            image = "unknown"
        running = bool(row.pop("running"))
        # Security options can carry local label/profile paths. Keep only the
        # exact control states; do not emit filenames or profile contents.
        options = row.pop("security") or []
        row["no_new_privileges"] = any(v in ("no-new-privileges","no-new-privileges=true") for v in options)
        row["seccomp"] = "unconfined" if "seccomp=unconfined" in options else (
            "custom" if any(v.startswith("seccomp=") for v in options) else "default")
        row["apparmor"] = row["apparmor"] if SAFE_NAME.fullmatch(row["apparmor"] or "") else "unknown"
        # Custom network names are not required to assess isolation.
        row["network_mode"] = row["network_mode"] if row["network_mode"] in (
            "host","none","bridge","default","") else "custom"
        row["pid_mode"] = row["pid_mode"] if row["pid_mode"] in ("","host","private") else "custom"
        key = json.dumps(row,sort_keys=True,separators=(",",":"))
        groups.setdefault(key,[]).append({"name":name,"image":image,"running":running})
    return [{"settings":json.loads(k),"containers":v} for k,v in sorted(groups.items())]


def main():
    if os.geteuid() != 0:
        raise SystemExit("Run on the intended production host with sudo; no changes made.")
    ids = run(["docker","ps","-aq","--no-trunc"]).split()
    if len(ids)>128 or any(not ID.fullmatch(i) for i in ids):
        raise SystemExit("Unexpected container inventory; no changes made.")
    rows = []
    for i in ids:
        rows.append(json.loads(run(["docker","inspect","--type","container","--format",TEMPLATE,i])))
    units = {}
    for unit in UNITS:
        try:
            raw = run(["systemctl","show",unit,*("--property="+p for p in PROPS)])
            values = dict(line.split("=",1) for line in raw.splitlines() if "=" in line)
            if values.get("LoadState") == "not-found":
                continue
            units[unit] = {k:v[:256] for k,v in values.items() if k in PROPS}
        except (ValueError, subprocess.SubprocessError, OSError):
            units[unit] = {"status":"unavailable"}
    hashes = {}
    for path,role in CONTROLLERS:
        p = Path(path)
        try:
            if p.is_file() and not p.is_symlink() and p.stat().st_size <= 1048576:
                hashes[role]=hashlib.sha256(p.read_bytes()).hexdigest()
        except OSError:
            hashes[role]="unavailable"
    print(json.dumps({"schema":"dawn-production-hardening-inventory-v1",
                      "read_only":True,"controller_hashes":hashes,
                      "container_groups":group_containers(rows),"units":units},
                     separators=(",",":"),sort_keys=True))


if __name__ == "__main__":
    main()
