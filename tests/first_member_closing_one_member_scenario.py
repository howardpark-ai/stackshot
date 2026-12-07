"""The board of one member: the sentences of first_member_closing_scenario.py name the one member (tests/run-suite first_member_closing_one_member)."""
import os, sys
sys.argv.append("--one")
HERE = os.path.dirname(os.path.abspath(__file__))
exec(compile(open(os.path.join(HERE, "first_member_closing_scenario.py")).read(), "first_member_closing_scenario.py", "exec"))
