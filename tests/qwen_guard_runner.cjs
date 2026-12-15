const path = require('node:path');
const merge = require(path.join(__dirname, '..', 'web', 'merge.js'));

let input = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', (chunk) => { input += chunk; });
process.stdin.on('end', () => {
  const p = JSON.parse(input);
  process.stdout.write(JSON.stringify({
    valid: merge.qwenStillValid(p.pending, p.currentToken, p.revision),
  }));
});
