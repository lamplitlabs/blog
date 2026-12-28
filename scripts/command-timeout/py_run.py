"""python3 py_run.py run|killpg SECONDS COMMAND: two ways to time out a shell command."""
import os
import signal
import subprocess
import sys

how, limit, cmd = sys.argv[1], float(sys.argv[2]), sys.argv[3]
if how == "run":
    try:
        subprocess.run(cmd, shell=True, capture_output=True, timeout=limit)
    except subprocess.TimeoutExpired:
        pass
else:
    p = subprocess.Popen(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        p.communicate(timeout=limit)
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(p.pid, signal.SIGKILL)  # also after a normal end
    except ProcessLookupError:
        pass
    p.wait()
