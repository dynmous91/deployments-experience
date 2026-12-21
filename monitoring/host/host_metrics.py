#!/usr/bin/env python3
"""Measures this machine as btop does, for Prometheus: processors, memory, disk, network, programs,
containers, the operating system, all deployed software, and the space that is in use.

It runs on the machine itself, because a container on a Mac only sees Docker's virtual machine.
scripts/monitoring.sh starts and stops it. Programs are reported by name and number only; their
command lines can contain passwords. Needs requirements.txt.
"""

import json
import os
import platform
import re
import subprocess
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psutil

ADDRESS = ("127.0.0.1", 9101)
PROJECT = Path(__file__).resolve().parents[2]
SERVICE = PROJECT / os.environ.get("APP_DIR", "../market-data") / "service"
TOP = 15
UNITS = {"B": 1, "kB": 1e3, "KB": 1e3, "MB": 1e6, "GB": 1e9, "TB": 1e12,
         "KiB": 2**10, "MiB": 2**20, "GiB": 2**30, "TiB": 2**40}
FOLDERS = {"disk queue": SERVICE / "data/queue", "log files": SERVICE / "data/logs", "backups": PROJECT / "market-data/backups"}

# The newest text of each part. Parts are measured at their own pace, so a slow one delays nothing.
parts = {}


def sample(name, value, **labels):
    quote = lambda v: str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    inside = ",".join(f'{k}="{quote(v)}"' for k, v in labels.items())
    return f"{name}{{{inside}}} {value}" if inside else f"{name} {value}"


def size(text):
    number, unit = re.fullmatch(r"([\d.]+)\s*(\w+)", text.strip()).groups()
    return float(number) * UNITS[unit]


def output(*command):
    return subprocess.run(command, capture_output=True, text=True, timeout=60, check=True).stdout


def machine():
    memory, swap = psutil.virtual_memory(), psutil.swap_memory()
    # On a Mac "/" is a part of the disk; free and total are those of the whole disk.
    disk, io = psutil.disk_usage("/"), psutil.disk_io_counters()
    lines = [sample("host_cpu_usage_ratio", share / 100, cpu=f"{n:02}")
             for n, share in enumerate(psutil.cpu_percent(percpu=True))]
    lines += [sample("host_load", load, minutes=m) for m, load in zip((1, 5, 15), psutil.getloadavg())]
    lines += [
        sample("host_memory_total_bytes", memory.total),
        sample("host_memory_available_bytes", memory.available),
        sample("host_swap_total_bytes", swap.total),
        sample("host_swap_used_bytes", swap.used),
        sample("host_disk_total_bytes", disk.total),
        sample("host_disk_free_bytes", disk.free),
        sample("host_disk_read_bytes_total", io.read_bytes),
        sample("host_disk_written_bytes_total", io.write_bytes),
        sample("host_boot_time_seconds", psutil.boot_time()),
    ]
    for name, count in psutil.net_io_counters(pernic=True).items():
        if re.match(r"(en|eth|wl)", name) and count.bytes_recv + count.bytes_sent:
            lines += [sample("host_network_received_bytes_total", count.bytes_recv, interface=name),
                      sample("host_network_sent_bytes_total", count.bytes_sent, interface=name)]
    return lines


def seconds(text):
    """Processor time as ps writes it: [days-][hours:]minutes:seconds."""
    days, _, clock = text.rpartition("-")
    total = 0.0
    for piece in clock.split(":"):
        total = total * 60 + float(piece)
    return total + 86400 * int(days or 0)


def system():
    """What this machine is: operating system, hardware and volumes."""
    sysctl = lambda name: output("sysctl", "-n", name).strip()
    if platform.system() == "Darwin":
        name, version, build = "macOS", platform.mac_ver()[0], output("sw_vers", "-buildVersion").strip()
        chip, model = sysctl("machdep.cpu.brand_string"), sysctl("hw.model")
    else:
        release = platform.freedesktop_os_release()
        name, version, build = release["NAME"], release.get("VERSION_ID", ""), release.get("VERSION_CODENAME", "")
        chip, model = re.search(r"model name\s*: (.*)|$", Path("/proc/cpuinfo").read_text())[1] or "", ""
    lines = [sample("host_os_info", 1, system=name, version=version, build=build, chip=chip, model=model,
                    kernel=f"{platform.system()} {platform.release()}", arch=platform.machine(),
                    hostname=platform.node())]
    # df knows what each volume holds; on a Mac they share one disk, and so the free space.
    for line in output("df", "-k", "-P").splitlines()[1:]:
        device, total, used, free, _, mount = line.split(None, 5)
        if device.startswith("/dev/") and int(used) > 100_000 and not mount.startswith("/private/var/folders"):
            lines += [sample("host_volume_used_bytes", int(used) * 1024, mount=mount),
                      sample("host_volume_free_bytes", int(free) * 1024, mount=mount),
                      sample("host_volume_total_bytes", int(total) * 1024, mount=mount)]
    return lines


earlier = {}


def programs():
    """The programs that use the most. From ps, which may also see those of other users."""
    global earlier
    now, found, used = time.monotonic(), [], {}
    for line in output("ps", "-A", "-o", "pid=,time=,rss=,comm=").splitlines():
        pid, clock, kibibytes, path = line.split(None, 3)
        used[pid] = (now, seconds(clock))
        before = earlier.get(pid)
        cores = max(0.0, (used[pid][1] - before[1]) / (now - before[0])) if before else 0.0
        found.append((cores, int(kibibytes) * 1024, pid, path.rsplit("/", 1)[-1]))
    earlier = used
    busiest = sorted(found, reverse=True)[:TOP]
    largest = sorted(found, key=lambda p: p[1], reverse=True)[:TOP]
    lines = [sample("host_processes", len(found))]
    for cores, memory, pid, name in {p[2]: p for p in busiest + largest}.values():
        lines += [sample("host_process_cpu_cores", round(cores, 4), pid=pid, program=name),
                  sample("host_process_memory_bytes", memory, pid=pid, program=name)]
    return lines


def containers():
    lines = []
    for line in output("docker", "stats", "--no-stream", "--format", "{{json .}}").splitlines():
        c = json.loads(line)
        received, sent = c["NetIO"].split("/")
        read, written = c["BlockIO"].split("/")
        memory, limit = c["MemUsage"].split("/")
        for name, value in (
            ("host_container_cpu_cores", float(c["CPUPerc"].rstrip("%")) / 100),
            ("host_container_memory_bytes", size(memory)),
            ("host_container_memory_limit_bytes", size(limit)),
            ("host_container_network_received_bytes_total", size(received)),
            ("host_container_network_sent_bytes_total", size(sent)),
            ("host_container_disk_read_bytes_total", size(read)),
            ("host_container_disk_written_bytes_total", size(written)),
        ):
            lines.append(sample(name, value, container=c["Name"]))
    return lines


def moment(text):
    """Docker writes nanoseconds, which Python does not read."""
    return datetime.fromisoformat(re.sub(r"(\.\d+)?Z$", "+00:00", text)).timestamp()


def software():
    """Every container of every project, running or not. Settings are not read; they can hold secrets."""
    lines = []
    numbers = output("docker", "ps", "-aq").split()
    shown = ('{"name":{{json .Name}},"image":{{json .Config.Image}},"state":{{json .State.Status}},'
             '"health":{{if .State.Health}}{{json .State.Health.Status}}{{else}}""{{end}},'
             '"started":{{json .State.StartedAt}},"finished":{{json .State.FinishedAt}},'
             '"restarts":{{.RestartCount}},"project":{{json (index .Config.Labels "com.docker.compose.project")}},'
             '"ports":{{json .NetworkSettings.Ports}}}')
    for line in output("docker", "inspect", "--format", shown, *numbers).splitlines() if numbers else []:
        c = json.loads(line)
        name, running = c["name"].lstrip("/"), c["state"] == "running"
        image, _, version = c["image"].partition("@")[0].rpartition(":")
        if not image or "/" in version:  # No version given: the whole text is the name.
            image, version = c["image"], ""
        bound = {(b["HostPort"], b["HostIp"] in ("127.0.0.1", "::1"))
                 for published in (c["ports"] or {}).values() for b in published or []}
        lines += [
            sample("host_software_info", 1, software=name, project=c["project"] or "", image=image,
                   version=version, state=(c["health"] or "running") if running else "stopped",
                   ports=", ".join(sorted({port for port, _ in bound}, key=int)),
                   reach=("this machine" if all(local for _, local in bound) else "network") if bound else ""),
            sample("host_software_since_timestamp_seconds", moment(c["started" if running else "finished"]),
                   software=name),
            sample("host_software_restarts", c["restarts"], software=name),
        ]
    return lines


def listeners():
    """Programs that accept connections. Without administrator rights a Mac shows only your own."""
    found, program = {}, ""
    # lsof also fails when it merely could not look at something.
    text = subprocess.run(["lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-F", "pcn"], capture_output=True,
                          text=True, timeout=60).stdout
    for line in text.splitlines():
        if line[0] == "c":
            program = line[1:]
        elif line[0] == "n":
            address, _, port = line[1:].rpartition(":")
            local = address in ("127.0.0.1", "[::1]")
            found[program, port] = found.get((program, port), True) and local
    return [sample("host_listener_info", 1, program=program, port=port,
                   reach="this machine" if local else "network") for (program, port), local in found.items()]


def storage():
    lines = []
    for line in output("docker", "system", "df", "--format", "{{json .}}").splitlines():
        kind = json.loads(line)
        lines += [sample("host_docker_storage_bytes", size(kind["Size"]), kind=kind["Type"].lower()),
                  sample("host_docker_reclaimable_bytes", size(kind["Reclaimable"].split("(")[0]),
                         kind=kind["Type"].lower())]
    for name, folder in FOLDERS.items():
        files = [f for f in folder.rglob("*") if f.is_file()]
        lines.append(sample("host_project_storage_bytes", sum(f.stat().st_size for f in files), kind=name))
    usage = json.loads(output("docker", "system", "df", "-v", "--format", "{{json .}}"))
    project = json.loads(output("docker", "compose", "--project-directory", str(PROJECT), "config",
                                "--format", "json"))["name"]
    for volume in usage["Volumes"]:
        if volume["Name"].startswith(project + "_") and volume["Size"] != "N/A":
            lines.append(sample("host_project_storage_bytes", size(volume["Size"]),
                                kind="volume " + volume["Name"].removeprefix(project + "_")))
    return lines


def repeat(part, period):
    while True:
        began = time.monotonic()
        try:
            lines, works = part(), 1
        except Exception as error:  # Docker may be stopped; the other parts must continue.
            print(f"{part.__name__}: {error}", flush=True)
            lines, works = [], 0
        lines.append(sample("host_measurement_works", works, part=part.__name__))
        parts[part.__name__] = "\n".join(lines)
        time.sleep(max(0.5, period - (time.monotonic() - began)))


class Metrics(BaseHTTPRequestHandler):
    def do_GET(self):
        body = ("\n".join(parts.values()) + "\n").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    server = ThreadingHTTPServer(ADDRESS, Metrics)
    for part, period in ((machine, 2), (programs, 5), (containers, 10), (software, 15),
                         (listeners, 30), (system, 60), (storage, 300)):
        threading.Thread(target=repeat, args=(part, period), daemon=True).start()
    server.serve_forever()
