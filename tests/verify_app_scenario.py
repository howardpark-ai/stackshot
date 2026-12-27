"""The running app, verified in the suite loop: every journey of verify_app_check.py (the doctor first), so CI runs what a change's author runs.

    tests/run-suite verify_app     → exit 0 / 1"""
import os, sys

check = os.path.join(os.path.dirname(os.path.abspath(__file__)), "verify_app_check.py")
os.execv(sys.executable, [sys.executable, check, "all"])
