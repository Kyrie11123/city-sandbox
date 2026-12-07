# 单文件离线 HTML、多城切换与自动化验收钩子范式

当用户要求“下载后双击 HTML 直接在浏览器里玩”，且项目包含几十 MB 的模型、地理数据甚至多座城市时，这套架构已在深/沪/杭三城合集中实测通过（单文件断网运行，零外部请求）。

> 配套通用打包脚手架见本 Skill 的 [scripts/build-offline-html.cjs](../../scripts/build-offline-html.cjs)。

---

## 1. 零依赖单文件内嵌协议

在 `file://` 文件协议下，浏览器默认禁止 `fetch('./model.glb')` 跨文件读取本地资源。离线单文件方案将所有二进制资产经 `gzip` 压缩后以 Base64 写入不可执行的 `<script>` 数据槽，运行时按需解压：

```html
<!-- 构建期由 build-offline-html.cjs 注入，浏览器不会当作 JS 执行 -->
<script type="application/octet-stream" id="city-data">H4sIAAAAAAAA/...</script>
<script type="application/octet-stream" id="landmark-model-tower">H4sIAAAAAAAA/...</script>
<script type="application/json" id="landmark-index">[{"id":"tower","name":"..."}]</script>
```

运行时统一解压工具（基于 Three.js 自带的 `fflate`，无需额外依赖）：

```js
import { gunzipSync } from 'three/addons/libs/fflate.module.js';

export function unpackGzip(id) {
  const b64 = document.getElementById(id)?.textContent.trim();
  if (!b64) throw new Error('缺少内嵌资源: ' + id);
  const bytes = Uint8Array.fromBase64
    ? Uint8Array.fromBase64(b64)
    : Uint8Array.from(atob(b64), c => c.charCodeAt(0));
  return gunzipSync(bytes); // 返回 Uint8Array，可直接交给 GLTFLoader.parse(bytes.buffer, ...)
}
```

### 关键安全转义
- 内嵌 JSON 时必须把 `<` 转义为 `\u003c`（防止内容里意外出现 `</script>` 截断 HTML）。
- 内嵌 `esbuild` 产物时必须 `.replace(/<\/script/gi, '<\\/script')`。
- 写入最终 HTML 时先写临时文件 `.new` 再 `fs.renameSync` 原子替换，防止构建中断损坏旧成品。

---

## 2. 多城合集（Atlas）懒加载与显存管理

三城合集单页面不能在首屏同时初始化三个 WebGL 渲染器，否则普通电脑极易触发 WebGL Context Lost 或 OOM：

1. **Hash 路由直达**：解析 `location.hash`（如 `#shenzhen`、`#shanghai`、`#hangzhou`），首屏只挂载目标城市，默认落在主城。
2. **首次切换才解压挂载**：非当前城市的 `<script id="sh-geography">` 数据静静躺在 DOM 里几乎不占显存；只有用户点击切换城市时，才首次执行 `gunzipSync` 并创建该城 `WebGLRenderer`。
3. **切走即暂停循环**：城市控制器暴露 `activate()` / `deactivate()`。切离某城时立即 `cancelAnimationFrame` 停掉渲染循环并隐藏容器；切回时恢复循环并重置时间增量 `dt = 0`（防止后台暂停 2 分钟后切回来动画瞬间跳变）。

---

## 3. 确定性视觉验收钩子（`?capture=1`）

在交付的网页中用不到 20 行代码暴露一个**仅在 `?capture=1` 时激活的确定性控制接口**，能带来两项巨大收益：
1. **Agent 自主视觉验收**：用无头 Chrome（CDP）自动跳到全景、背面、基座、日/夜、灯光秀波峰多个时刻批量截图拼网格，自己“睁眼检查”有无穿模、悬空、色差和遮挡。
2. **无缝派生航拍/穿越机宣传片**：直接按帧精确推进 `show_t` / `water_t` 并注入 6-DOF 相机位姿（`eye / aim / fov / roll`），无丢帧、无卡顿直出 1080p/4K 电影级视频。

```js
if (new URLSearchParams(location.search).get('capture') === '1') {
  window.sandboxCapture = {
    setNight: (on) => setNightMode(!!on),
    setLabels: (on) => setLabelsVisible(!!on),
    setPose: ({ eye, aim, fov = 56, roll = 0 }) => {
      controls.enabled = false;
      camera.fov = fov;
      camera.updateProjectionMatrix();
      camera.position.set(...eye);
      // 支持带滚转角的 6-DOF 机位（roll = 0 时退化为标准水平相机）
      const f = new THREE.Vector3(...aim).sub(camera.position).normalize();
      const r = new THREE.Vector3(-f.z, 0, f.x).normalize();
      const u = new THREE.Vector3().crossVectors(r, f);
      camera.up.copy(u.multiplyScalar(Math.cos(roll)).addScaledVector(r, Math.sin(roll))).normalize();
      camera.lookAt(...aim);
      camera.updateMatrixWorld(true);
    },
    time: (showSec, waterSec = showSec) => {
      uniforms.showTime.value = showSec;
      uniforms.waterTime.value = waterSec;
      water?.invalidate?.(); // 强制平面反射同步刷新
      renderer.render(scene, camera);
    },
  };
}
```
