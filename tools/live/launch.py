"""Start the test game and wait for the title screen (no key presses). Prints the pid."""
import subprocess, time
p = subprocess.Popen([r"G:\Programming\Dokapon-Workspace\ActualGame\DkkStm.exe"], cwd=r"G:\Programming\Dokapon-Workspace\ActualGame")
time.sleep(20)
print(p.pid)
