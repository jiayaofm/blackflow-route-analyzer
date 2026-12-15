const path = require('node:path');
const merge = require(path.join(__dirname, '..', 'web', 'merge.js'));

let input = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', (chunk) => { input += chunk; });
process.stdin.on('end', () => {
  const payload = JSON.parse(input);
  const result = merge.reconcileTemplate(payload.candidate, payload.res, payload.frameId, payload.currentId);
  result.unresolvedPending = merge.unresolvedPending(result, payload.dispositions || {});
  process.stdout.write(JSON.stringify(result));
});
