const http = require('http');
const fs = require('fs');
const path = require('path');

const baseDir = path.resolve(__dirname);

http.createServer((req, res) => {
    res.setHeader('Access-Control-Allow-Origin', '*');
    res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate, proxy-revalidate'); // Sem cache!

    let reqPath;
    try {
        reqPath = decodeURIComponent((req.url || '/').split('?')[0]);
    } catch {
        res.writeHead(400);
        res.end('Bad request');
        return;
    }

    if (reqPath.includes('\0')) {
        res.writeHead(400);
        res.end('Bad request');
        return;
    }

    const normalizedReqPath = reqPath.startsWith('/') ? reqPath : '/' + reqPath;
    const resolved = path.resolve(baseDir, '.' + normalizedReqPath);

    if (resolved !== baseDir && !resolved.startsWith(baseDir + path.sep)) {
        res.writeHead(403);
        res.end('Forbidden');
        return;
    }

    if (fs.existsSync(resolved) && fs.statSync(resolved).isFile()) {
        res.writeHead(200, { 'Content-Type': 'application/javascript' });
        res.end(fs.readFileSync(resolved));
    } else {
        res.writeHead(404);
        res.end('Not found');
    }
}).listen(8123, '127.0.0.1', () => {
    console.log('Servidor local rodando em http://127.0.0.1:8123/');
});
