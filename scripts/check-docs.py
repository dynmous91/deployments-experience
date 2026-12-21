#!/usr/bin/env python3
"""Checks that the documentation matches the files: links and their headings exist, every alert has
a line in the runbook that it points to and is expected to fire in a test, and no runbook describes an
alert that is gone.

Links into a project's own repository are checked too, so it must be beside this folder.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ONLINE = "https://github.com/dynmous91/deployments-experience/blob/main/"
RULES = {"monitoring/prometheus/alerts.yml": "docs/OPERATIONS.md",
         **{str(f.relative_to(ROOT)): f"{f.relative_to(ROOT).parts[0]}/docs/OPERATIONS.md"
            for f in ROOT.glob("*/monitoring/alerts.yml")}}
problems = []


def headings(path):
    """The anchors that GitHub gives to the headings of a page."""
    text = re.sub(r"^\s*```.*?^\s*```", "", path.read_text(), flags=re.M | re.S)
    return {re.sub(r"[^\w\- ]", "", title.strip().lower()).replace(" ", "-")
            for title in re.findall(r"^#+ (.+)$", text, re.M)}


def check_link(source, folder, link):
    name, _, anchor = link.partition("#")
    target = (folder / name).resolve() if name else source
    if not target.exists():
        problems.append(f"{source.relative_to(ROOT)}: {link} does not exist")
    elif anchor and target.suffix == ".md" and anchor not in headings(target):
        problems.append(f"{source.relative_to(ROOT)}: {link} has no such heading")


for page in sorted(ROOT.rglob("*.md")):
    for link in re.findall(r"\]\(([^)\s]+)\)", page.read_text()):
        if not re.match(r"[a-z]+:", link):
            check_link(page, page.parent, link)

for rules, runbook in RULES.items():
    text = (ROOT / rules).read_text()
    alerts = re.findall(r"^\s*- alert: (\w+)", text, re.M)
    links = re.findall(r"^\s*runbook_url: (\S+)", text, re.M)
    if len(links) != len(alerts):
        problems.append(f"{rules}: {len(alerts)} alerts, but {len(links)} have a runbook_url")
    for link in links:
        if link.startswith(ONLINE):
            check_link(ROOT / rules, ROOT, link.removeprefix(ONLINE))
        else:
            problems.append(f"{rules}: {link} is not in this repository")
    tested = re.findall(r'alertname="(\w+)"', (ROOT / rules).with_name("alerts.test.yml").read_text())
    problems += [f"{rules}: no test expects {a} to fire" for a in sorted(set(alerts) - set(tested))]
    described = re.findall(r"^\| `([A-Z]+[a-z]\w*)`", (ROOT / runbook).read_text(), re.M)
    problems += [f"{runbook}: {a} is not described" for a in set(alerts) - set(described)]
    problems += [f"{runbook}: {a} is described but does not exist" for a in set(described) - set(alerts)]

print("\n".join(problems) or "Links, headings and alerts agree.")
sys.exit(bool(problems))
