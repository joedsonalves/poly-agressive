"""Agendador do Windows.

- Heartbeat: uma tarefa que acorda a cada minuto e chama `pa heartbeat --beat` neste clone. Quem decide se o
  heartbeat venceu é o próprio robô (schedule.heartbeat_minutes), então mudar o intervalo não exige mexer na tarefa.
- Dashboard: uma tarefa que sobe o painel web (porta 8788) quando eu faço logon.

As duas rodam só com o usuário logado (o agente precisa do meu Chrome) e sem janela (pythonw). Ficam numa pasta
própria (\\PolyAgressive) para não se misturar com as do Poly-Predictor.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from xml.sax.saxutils import escape

from polyagressive.config import paths

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FOLDER = "PolyAgressive"
HB_TASK = f"\\{FOLDER}\\Heartbeat"
DASH_TASK = f"\\{FOLDER}\\Dashboard"


def _user() -> str:
    domain = os.environ.get("USERDOMAIN", "")
    user = os.environ.get("USERNAME", "")
    return f"{domain}\\{user}" if domain else user


def pythonw() -> str:
    exe = paths.venv_scripts / "pythonw.exe"
    if not exe.exists():
        raise FileNotFoundError(f"não achei {exe}; crie o venv do projeto antes de instalar o agendador")
    return str(exe)


def _xml(description: str, arguments: str, trigger: str, time_limit: str, extra_settings: str = "") -> str:
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Author>Poly-Agressive</Author>
    <Description>{escape(description)}</Description>
  </RegistrationInfo>
  <Triggers>
    {trigger}
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{escape(_user())}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>{time_limit}</ExecutionTimeLimit>
    <Priority>7</Priority>{extra_settings}
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(pythonw())}</Command>
      <Arguments>{escape(arguments)}</Arguments>
      <WorkingDirectory>{escape(str(paths.root))}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def _register(name: str, xml: str) -> None:
    paths.ensure()
    tmp = paths.data / f"task-{name.rsplit(chr(92), 1)[-1].lower()}.xml"
    tmp.write_text(xml, encoding="utf-16")
    try:
        proc = subprocess.run(["schtasks", "/Create", "/TN", name, "/XML", str(tmp), "/F"], capture_output=True,
                              text=True, errors="replace", creationflags=NO_WINDOW)
    finally:
        tmp.unlink(missing_ok=True)
    if proc.returncode != 0:
        raise RuntimeError(f"schtasks falhou: {(proc.stderr or proc.stdout).strip()}")


def install_heartbeat() -> str:
    # Repetição de 1 minuto sem duração = para sempre; depois de reiniciar o PC ela volta sozinha no logon.
    trigger = """<TimeTrigger>
      <Repetition>
        <Interval>PT1M</Interval>
        <StopAtDurationEnd>false</StopAtDurationEnd>
      </Repetition>
      <StartBoundary>2026-01-01T00:00:00</StartBoundary>
      <Enabled>true</Enabled>
    </TimeTrigger>"""
    xml = _xml("Acorda o Poly-Agressive a cada minuto; o robô roda o heartbeat quando o intervalo configurado vence.",
               "-m polyagressive heartbeat --beat", trigger, "PT1H")
    _register(HB_TASK, xml)
    return HB_TASK


def install_dashboard() -> str:
    trigger = f"""<LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{escape(_user())}</UserId>
      <Delay>PT30S</Delay>
    </LogonTrigger>"""
    restart = """
    <RestartOnFailure>
      <Interval>PT1M</Interval>
      <Count>999</Count>
    </RestartOnFailure>"""
    xml = _xml("Sobe o dashboard do Poly-Agressive (http://127.0.0.1:8788) no logon.", "-m polyagressive dashboard",
               trigger, "PT0S", restart)
    _register(DASH_TASK, xml)
    return DASH_TASK


def remove(name: str) -> bool:
    proc = subprocess.run(["schtasks", "/Delete", "/TN", name, "/F"], capture_output=True, text=True, errors="replace",
                          creationflags=NO_WINDOW)
    return proc.returncode == 0


def run_now(name: str) -> bool:
    proc = subprocess.run(["schtasks", "/Run", "/TN", name], capture_output=True, text=True, errors="replace",
                          creationflags=NO_WINDOW)
    return proc.returncode == 0


def restart(name: str) -> bool:
    subprocess.run(["schtasks", "/End", "/TN", name], capture_output=True, text=True, errors="replace", creationflags=NO_WINDOW)
    time.sleep(1.5)
    return run_now(name)


def info(name: str = HB_TASK) -> dict | None:
    """Estado da tarefa via PowerShell (o schtasks devolve rótulos traduzidos, frágeis de interpretar)."""
    path, task = name.rsplit("\\", 1)
    script = (
        f"$t = Get-ScheduledTask -TaskPath '{path}\\' -TaskName '{task}' -ErrorAction SilentlyContinue; "
        "if ($t) { $i = $t | Get-ScheduledTaskInfo; "
        "$last = if ($i.LastRunTime) { $i.LastRunTime.ToString('o') } else { $null }; "
        "$next = if ($i.NextRunTime) { $i.NextRunTime.ToString('o') } else { $null }; "
        "[pscustomobject]@{State=[string]$t.State; LastRun=$last; "
        "NextRun=$next; LastResult=$i.LastTaskResult; "
        "Command=$t.Actions[0].Execute; Args=$t.Actions[0].Arguments; Dir=$t.Actions[0].WorkingDirectory} | ConvertTo-Json -Compress }"
    )
    proc = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                          text=True, errors="replace", timeout=60, creationflags=NO_WINDOW)
    out = proc.stdout.strip()
    if not out:
        return None
    try:
        return json.loads(out)
    except ValueError:
        return None


def status_line(name: str = HB_TASK) -> str:
    i = info(name)
    if not i:
        return "não instalado (pa schedule install no clone do robô)"
    here = os.path.normcase(os.path.abspath(i.get("Dir") or "")) == os.path.normcase(str(paths.root))
    where = "" if here else f" — aponta para outro clone: {i.get('Dir')}"
    return f"{i.get('State')} | último disparo {str(i.get('LastRun', ''))[:16].replace('T', ' ')} (código {i.get('LastResult')}){where}"
