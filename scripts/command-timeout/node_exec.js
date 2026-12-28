// node node_exec.js SECONDS COMMAND: child_process.exec with its timeout option.
const { exec } = require('node:child_process');
exec(process.argv[3], { timeout: Number(process.argv[2]) * 1000 }, () => process.exit(0));
