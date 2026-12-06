import assert from 'node:assert/strict';
import {readFileSync, existsSync, readdirSync} from 'node:fs';
for (const page of ['index.html','dashboard/index.html','login/index.html']) {
 const html=readFileSync(`dist-pages/${page}`,'utf8');
 if(page!=='login/index.html')assert.ok(html.includes(page.startsWith('dashboard')?'data-page="dashboard"':'data-page="home"'));
 const assets=page==='login/index.html'?[]:[...html.matchAll(/(?:src|href)="([^"]+)"/g)].map(m=>m[1]);
 if(page!=='login/index.html')assert.ok(assets.length>=2);
 for(const asset of assets) {
  assert.ok(asset.startsWith('/'),`Wrong base path: ${asset}`);
  assert.ok(existsSync(`dist-pages/${asset.slice(1)}`),`Missing asset: ${asset}`);
 }
}
const js=readdirSync('dist-pages/assets').filter(f=>f.endsWith('.js')).map(f=>readFileSync(`dist-pages/assets/${f}`,'utf8')).join('');
assert.ok(js.includes('/dashboard/'));
console.log('Public landing, protected dashboard, and login assets passed.');
