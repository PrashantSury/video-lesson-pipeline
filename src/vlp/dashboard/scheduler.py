"""Export a Windows Task Scheduler definition. Never install it automatically."""

import subprocess
import xml.etree.ElementTree as ET
from datetime import date, time
from pathlib import Path

from vlp.dashboard.app import command


def definition(root: Path, run_id: str, at: str) -> bytes:
    if len(at) != 5 or at[2] != ":":
        raise ValueError("use a local time in HH:MM format")
    when = time.fromisoformat(at).isoformat()
    argv = command(root, "scheduled-resume", run_id)
    task = ET.Element("Task", {"xmlns": "http://schemas.microsoft.com/windows/2004/02/mit/task", "version": "1.2"})
    trigger = ET.SubElement(ET.SubElement(task, "Triggers"), "CalendarTrigger")
    ET.SubElement(trigger, "StartBoundary").text = f"{date.today().isoformat()}T{when}"
    ET.SubElement(ET.SubElement(trigger, "ScheduleByDay"), "DaysInterval").text = "1"
    settings = ET.SubElement(task, "Settings")
    ET.SubElement(settings, "MultipleInstancesPolicy").text = "IgnoreNew"
    ET.SubElement(settings, "Enabled").text = "true"
    ET.SubElement(settings, "StartWhenAvailable").text = "true"
    executor = ET.SubElement(ET.SubElement(task, "Actions"), "Exec")
    ET.SubElement(executor, "Command").text = argv[0]
    ET.SubElement(executor, "Arguments").text = subprocess.list2cmdline(argv[1:])
    ET.SubElement(executor, "WorkingDirectory").text = str(root.resolve())
    return ET.tostring(task, encoding="utf-16", xml_declaration=True)
