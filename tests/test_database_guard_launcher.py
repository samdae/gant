"""Exercise the real Windows task definition without registering or starting anything."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "register-database-guard.ps1"

# Invoke actual New-ScheduledTask* constructors. Route scheduler I/O only to this
# in-memory fixture, including for the install/start path and negative tests.
HARNESS = r"""
$ErrorActionPreference = 'Stop'
$global:saved = $null
$global:starts = 0
$global:writes = 0
function Read-FixtureTask($TaskPath, $TaskName) {
    if ($TaskPath -ne '\' -or ($TaskName -and $TaskName -ne 'TradingAgents Database Guard')) {
        throw 'Wrong task path or name'
    }
    return $global:saved
}
function Add-FixtureTask($TaskName, $TaskPath, $InputObject) {
    if ($TaskName -ne 'TradingAgents Database Guard' -or $TaskPath -ne '\' -or $global:saved -or $args) {
        throw 'Unexpected write'
    }
    $global:writes++
    $global:saved = [pscustomobject]@{
        TaskName=$TaskName; State='Ready'; Triggers=$InputObject.Triggers; Actions=$InputObject.Actions
        Settings=$InputObject.Settings; Principal=$InputObject.Principal; Description=$InputObject.Description
    }
}
function Start-FixtureTask($TaskPath, $TaskName) {
    if ($TaskName -ne $global:saved.TaskName -or $TaskPath -ne '\') { throw 'Wrong task start' }
    $global:starts++
    if ($env:GUARD_TEST -ne 'exited') { $global:saved.State = 'Running' }
}
function Wait-FixtureTick($Seconds) {}
$entry = Join-Path $PSScriptRoot 'scripts\register-database-guard.ps1'
& $entry -CheckOnly
if ($global:writes -or $global:starts) { throw 'Check-only altered state' }
& $entry
& $entry
& $entry -CheckOnly
if ($global:writes -ne 1 -or $global:starts -ne 1) { throw 'Duplicate register or start' }
$global:saved.State = 'Ready'
& $entry -CheckOnly
if ($global:starts -ne 1) { throw 'Check-only resumed maintenance' }
& $entry
if ($global:starts -ne 2) { throw 'Failed to resume a stopped task' }
$global:saved.Actions[0].Arguments = '-c "unexpected"'
try {
    & $entry
    throw 'Collision accepted'
} catch {
    if ($_.Exception.Message -notlike '*name collision*') { throw }
}
"""


@unittest.skipUnless(sys.platform == "win32", "Windows Task Scheduler")
class DatabaseGuardLauncherTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="guard fixture ")
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name).resolve()
        self.python = self.project / ".venv" / "Scripts" / "pythonw.exe"
        self.guard = self.project / "scripts" / "database-guard.py"
        for file in (self.python, self.guard):
            file.parent.mkdir(parents=True, exist_ok=True)
            file.touch()
        source = SCRIPT.read_text(encoding="utf-8-sig")
        for original, stub in (
            ("Get-ScheduledTask ", "Read-FixtureTask "),
            ("Register-ScheduledTask ", "Add-FixtureTask "),
            ("Start-ScheduledTask ", "Start-FixtureTask "),
            ("Start-Sleep ", "Wait-FixtureTick "),
        ):
            self.assertIn(original, source)
            source = source.replace(original, stub)
        self.assertNotIn("-Force", source)
        self.assertNotIn("Stop-ScheduledTask", source)
        (self.guard.parent / SCRIPT.name).write_text(source, encoding="utf-8-sig")
        self.entry = self.project / "fixture.ps1"
        self.entry.write_text(HARNESS, encoding="utf-8-sig")

    def invoke(self, scenario="normal"):
        return subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", str(self.entry)],
            env=dict(os.environ, GUARD_TEST=scenario), text=True, errors="replace",
            capture_output=True, timeout=45,
        )

    def test_check_install_restart_idempotence_and_collision(self):
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        plans = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([item["state"] for item in plans],
                         ["Missing", "Running", "Running", "Running", "Ready", "Running"])
        plan = plans[0]
        self.assertTrue(plan["checkOnly"])
        self.assertEqual(plan["task"], "TradingAgents Database Guard")
        self.assertEqual(plan["execute"], str(self.python))
        self.assertEqual(plan["arguments"], f'-I -S "{self.guard}"')
        self.assertEqual(plan["workingDirectory"], str(self.project))
        self.assertEqual(plan["trigger"], "MSFT_TaskLogonTrigger")
        self.assertEqual(plan["logon"], "Interactive")
        self.assertEqual(plan["runLevel"], "Limited")
        self.assertTrue(plan["hidden"])
        self.assertTrue(plan["allowOnBattery"])
        self.assertEqual(plan["multipleInstances"], "IgnoreNew")
        self.assertEqual(plan["executionTimeLimit"], "PT0S")
        self.assertEqual(plan["restartInterval"], "PT1M")
        self.assertGreater(plan["restartCount"], 0)

    def test_exited_guard_is_not_reported_as_running(self):
        result = self.invoke("exited")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("did not stay running", result.stderr)

    def test_missing_guard_cannot_be_registered(self):
        self.guard.unlink()
        result = self.invoke()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Guard prerequisite not found", result.stderr)
