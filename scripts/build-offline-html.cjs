#!/usr/bin/env node
/**
 * 通用单文件离线 3D 城市沙盘打包脚手架（基于三城沙盘实测架构提炼）
 *
 * 用法：
 *   node scripts/build-offline-html.cjs --config build-manifest.json
 *
 * build-manifest.json 示例：
 * {
 *   "entry": "src/main.js",
 *   "shell": "src/shell.html",
 *   "out": "dist/city-sandbox.html",
 *   "assets": [
 *     { "id": "city-data", "file": "data/city-local.json", "mode": "gzip-base64" },
 *     { "id": "landmark-index", "file": "src/landmark-index.json", "mode": "json" },
 *     { "id": "landmark-model-tower", "file": "src/assets/tower.glb", "mode": "gzip-base64", "check": "glb" },
 *     { "id": "landmark-photo-tower", "file": "references/tower/photo.jpg", "mode": "base64", "check": "jpg" }
 *   ]
 * }
 */

const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');

function parseArgs(argv) {
  const out = {};
  for (let i = 2; i < argv.length; i++) {
    if (argv[i] === '--config' && argv[i + 1]) {
      out.config = argv[++i];
    }
  }
  return out;
}

function validateMagic(buf, kind, file) {
  if (!kind) return;
  if (kind === 'glb') {
    if (buf.length < 12 || buf.toString('ascii', 0, 4) !== 'glTF' || buf.readUInt32LE(8) !== buf.length) {
      throw new Error(`GLB 文件头或长度校验失败: ${file}`);
    }
  } else if (kind === 'jpg' || kind === 'jpeg') {
    if (buf.length < 2 || buf.readUInt16BE(0) !== 0xffd8) {
      throw new Error(`JPEG 文件头校验失败: ${file}`);
    }
  } else if (kind === 'png') {
    if (buf.length < 4 || buf.readUInt32BE(0) !== 0x89504e47) {
      throw new Error(`PNG 文件头校验失败: ${file}`);
    }
  }
}

const safeJson = (text) => text.replace(/</g, '\\u003c');
const safeScript = (code) => code.replace(/<\/script/gi, '<\\/script');

async function main() {
  const args = parseArgs(process.argv);
  const manifestPath = path.resolve(args.config || 'build-manifest.json');
  if (!fs.existsSync(manifestPath)) {
    throw new Error(`找不到打包清单: ${manifestPath}\n请先创建 build-manifest.json 或通过 --config 指定路径。`);
  }

  const root = path.dirname(manifestPath);
  const cfg = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
  const esbuild = require('esbuild');

  // 1. 打包前端入口 JS（IIFE 格式确保 file:// 协议零 CORS 报错）
  const entryPath = path.resolve(root, cfg.entry);
  const bundle = await esbuild.build({
    entryPoints: [entryPath],
    bundle: true,
    write: false,
    minify: cfg.minify !== false,
    format: 'iife',
    legalComments: 'inline',
    charset: 'utf8',
    target: cfg.target || ['chrome109', 'edge109', 'firefox116', 'safari16.4'],
  });
  const appJs = safeScript(bundle.outputFiles[0].text);

  // 2. 逐项校验并内嵌离线资产（支持 gzip-base64 / base64 / json / text）
  const slots = [];
  const seenIds = new Set();
  for (const item of cfg.assets || []) {
    if (!item.id || seenIds.has(item.id)) {
      throw new Error(`资产 id 为空或重复: ${item.id}`);
    }
    seenIds.add(item.id);
    const filePath = path.resolve(root, item.file);
    const buf = fs.readFileSync(filePath);
    validateMagic(buf, item.check, item.file);

    const mode = item.mode || 'gzip-base64';
    if (mode === 'gzip-base64') {
      const level = Number.isInteger(item.level) ? item.level : 7;
      const b64 = zlib.gzipSync(buf, { level }).toString('base64');
      slots.push(`<script type="application/octet-stream" id="${item.id}">${b64}</script>`);
    } else if (mode === 'base64') {
      slots.push(`<script type="application/octet-stream" id="${item.id}">${buf.toString('base64')}</script>`);
    } else if (mode === 'json') {
      // 验证 JSON 合法性并转义 < 避免截断 script 标签
      const normalized = safeJson(JSON.stringify(JSON.parse(buf.toString('utf8'))));
      slots.push(`<script type="application/json" id="${item.id}">${normalized}</script>`);
    } else if (mode === 'text') {
      slots.push(`<script type="text/plain" id="${item.id}">${safeScript(buf.toString('utf8'))}</script>`);
    } else {
      throw new Error(`不支持的内嵌模式: ${mode}`);
    }
  }

  // 3. 注入 HTML 壳并原子写入
  const shellPath = path.resolve(root, cfg.shell);
  const shellHtml = fs.readFileSync(shellPath, 'utf8');
  const marker = cfg.marker || '<!-- APP_SCRIPT -->';
  if (!shellHtml.includes(marker)) {
    throw new Error(`HTML 壳缺少注入占位符 ${marker}: ${shellPath}`);
  }

  const injected = `${slots.join('\n')}\n<script>${appJs}</script>`;
  const outPath = path.resolve(root, cfg.out || 'dist/city-sandbox.html');
  fs.mkdirSync(path.dirname(outPath), { recursive: true });
  const tempPath = `${outPath}.new`;
  fs.writeFileSync(tempPath, shellHtml.replace(marker, () => injected), 'utf8');
  fs.renameSync(tempPath, outPath);

  const mb = (fs.statSync(outPath).size / (1024 * 1024)).toFixed(2);
  console.log(`[build-offline-html] OK -> ${outPath} (${mb} MB, ${slots.length} embedded assets)`);
  if (Number(mb) > 100) {
    console.warn('[build-offline-html] 提示：单文件超过 100 MB，公开发布到 GitHub 时请通过 Releases 附件分发，勿直接推送主分支。');
  }
}

main().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
