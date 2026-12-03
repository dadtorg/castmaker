#!/bin/sh
set -eu
umask 077
# The agent starts the lifecycle guard before preparing the renderer.
unset PYTHONPATH
exec python3 /opt/castden/podagent.py "$@"
