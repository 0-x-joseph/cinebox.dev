// CLI runner: same collection/environment as Postman Desktop, real nginx entrypoint.
const {spawnSync} = require('child_process');
const fs = require('fs');
const path = require('path');

const root = path.resolve(__dirname, '..');
const environmentPath = path.join(root, 'environments', 'Compose.local.postman_environment.json');
if (!fs.existsSync(environmentPath)) {
  console.error('Missing fixtures environment. Run: npm run prepare:fixtures');
  process.exit(2);
}
if (!fs.existsSync(path.join(root, 'fixtures', 'avatar.png'))) {
  console.error('Missing fixtures/avatar.png for the avatar upload request.');
  process.exit(2);
}
const environment = JSON.parse(fs.readFileSync(environmentPath, 'utf8'));
const baseUrl = environment.values.find((item) => item.key === 'base_url').value;
const reporter = path.join(root, 'reports', 'newman-report.json');
fs.mkdirSync(path.dirname(reporter), {recursive: true});
// Every request disables Postman's cookie jar and manages cookies itself, so no
// shared jar file is needed (and a malformed one would abort the run).
// Exactly one environment: the generated file already contains the committed
// template flags plus the private fixture values. Passing a second environment
// file here masks fixture values (Newman merges with the last file winning).
// Requested folders. The credential lifecycle folder mutates fixture passwords,
// so run the whole collection for a clean full pass; folder runs are for triage.
const folderFilter = process.argv.slice(2);
const args = [
  'run', path.join(root, 'Cinebox.postman_collection.json'),
  '-e', environmentPath,
  '--reporters', 'cli,json', '--reporter-json-export', reporter,
  '--color', 'on', '--timeout-request', '60000', '--timeout-script', '30000',
  '--ignore-redirects', '--insecure',
];
// A positional folder argument is ignored by newman; --folder is what filters.
for (const folder of folderFilter) args.push('--folder', folder);
const result = spawnSync('npx', ['newman', ...args], {stdio: 'inherit'});
if (result.status !== null && result.status !== 0) {
  console.error(`\nNewman failed for ${baseUrl}. Report: ${reporter}`);
}
process.exit(result.status === null ? 1 : result.status);