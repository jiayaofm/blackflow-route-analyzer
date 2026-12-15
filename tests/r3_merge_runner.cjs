const path = require('node:path');
const merge = require(path.join(__dirname, '..', 'web', 'merge.js'));

let input = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', (chunk) => { input += chunk; });
process.stdin.on('end', () => {
  const payload = JSON.parse(input);
  const result = merge.mergeCandidates(payload);
  process.stdout.write(JSON.stringify({
    nodes: result.nodes,
    edges: result.edges,
    current: result.current,
    renamed: result.renamed,
    duplicateRawIds: result.duplicateRawIds,
    reliable: result.match.reliable,
    pairs: result.match.pairs,
  }));
});
