#!/bin/sh
# Scheduled check: Hive runs scripts from .hive/ only; the audit itself stays in tools/.
exec "$(dirname "$0")/../../tools/audit_dependencies.sh"
