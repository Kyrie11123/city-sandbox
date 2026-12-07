# 城市水面、波浪与平面镜面反射范式（源自深圳/上海）

城市沙盘里的水面决定了一半的夜景高级感。三城实战沉淀出两套互补方案，按城市水体形态选用：

| 水体类型 | 推荐方案 | 代表城市 |
| --- | --- | --- |
| 开阔海湾 / 大湖 | 自适应加密网格 + 屏幕空间滤波重力浪 + 岸线碎浪泡沫 | 深圳湾（`src/water-motion.js`） |
| 穿城大江 / 倒影河道 | `Three.js Reflector` 限频平面反射 + `fwidth` 涟漪法线 + 沿江石砌驳岸 | 上海黄浦江（`src/shanghai/river.js`） |

---

## 1. 自适应水网格（近密远疏 + 内河细分）

不要用一块均匀高密度的超大平面（浪费顶点）或一块 2 个三角形的方片（无法做波浪起伏与精准岸线）：
- **开阔海面**：近处 `4 m` 步长加密到 `224 m`，向外按 `×1.095` 指数放宽至地平线（`130 km`），用很少的顶点就能既保近景波浪又撑满视距。
- **内河/湖泊多边形**：从 OSM 水面多边形三角化后，对超长边做**世界坐标中点递归二分**（`maxEdge` 如 `60–85 m`），共享边在中点坐标完全一致，跨分块无裂缝。

```js
// 近密远疏海面网格核心思路
export function makeAdaptiveOceanGrid(THREE, nearDist = 224, farDist = 130000) {
  const half = [0];
  for (let d = 4; d <= nearDist; d += 4) half.push(d);
  let dist = nearDist, step = 4;
  while (dist < farDist) {
    step = Math.min(step * 1.095, 14000);
    dist += step;
    half.push(dist);
  }
  const axis = half.slice(1).reverse().map(x => -x).concat(half);
  const w = axis.length, pos = new Float32Array(w * w * 3), idx = [];
  for (let z = 0; z < w; z++) {
    for (let x = 0; x < w; x++) {
      const i = z * w + x;
      pos[i * 3] = axis[x]; pos[i * 3 + 2] = axis[z];
      if (x + 1 < w && z + 1 < w) idx.push(i, i + w, i + 1, i + 1, i + w, i + w + 1);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.setIndex(idx);
  g.computeBoundingSphere();
  return g;
}
```

---

## 2. 限频平面镜面反射 + 抗锯齿波纹（上海黄浦江模式）

直接每帧全分辨率跑 `Reflector` 会让普通笔记本掉帧一半。实战验证的最佳平衡是：**中等分辨率反射贴图（如 `1152×704`）+ 动静分频刷新（相机移动时 `82 ms`、静止时 `155 ms` 刷一次，录屏/截图模式支持 `invalidate()` 强制逐帧刷新）**：

```js
import { Reflector } from 'three/addons/objects/Reflector.js';

const water = new Reflector(riverGeom, {
  shader: riverShader,
  textureWidth: 1152,
  textureHeight: 704,
  multisample: 0,
  clipBias: 0.0014,
});
water.rotation.x = -Math.PI / 2;

// 限频反射更新：交互流畅，且暴露 invalidate() 给昼夜切换或离线抓帧使用
const origRender = water.onBeforeRender.bind(water);
let lastTime = -1000, invalid = true;
const lastMat = new THREE.Matrix4();
water.onBeforeRender = (renderer, scene, camera, ...rest) => {
  if (!camera.isPerspectiveCamera) return;
  const now = performance.now();
  const moved = !lastMat.equals(camera.matrixWorld);
  if (invalid || now - lastTime > (moved ? 82 : 155)) {
    origRender(renderer, scene, camera, ...rest);
    lastMat.copy(camera.matrixWorld);
    lastTime = now;
    invalid = false;
  }
};
```

### 片元防闪烁核心（必须加 `fwidth` 衰减）
远处高频正弦波一旦小于 1 个像素就会变成雪花噪点。对每一阶波纹用 `1.0 - smoothstep(0.65, 3.1, fwidth(phase))` 做频带消隐，并用 Fresnel 菲涅尔公式在掠射角提升倒影权重、垂直俯视时透出深水底色：

```glsl
float waveFiltered(float u) {
  return cos(u) * (1.0 - smoothstep(0.8, 3.14, fwidth(u)));
}
// 3-tap 柔和采样反射贴图，消除细塔尖倒影锯齿
vec2 q = clamp(uv + slope * distort, vec2(0.004), vec2(0.996));
vec3 mirror = texture2D(tDiffuse, q).rgb * 0.68
            + texture2D(tDiffuse, q + vec2(0.0009, 0.0021)).rgb * 0.16
            + texture2D(tDiffuse, q - vec2(0.0009, 0.0021)).rgb * 0.16;
vec3 surface = mix(deepWater, mirror, mix(0.14 + 0.48 * fresnel, 0.38 + 0.54 * fresnel, night));
```

---

## 3. 驳岸与岸线防穿帮
- 沿 OSM 水体轮廓线挤出 `6 m` 深垂直石砌驳岸与防汛墙（顶部标高取 `max(waterLevel + 0.55, ground(x, z)) + 0.12`），可彻底消除“水面和地形接缝露白边”以及“波浪穿进堤岸马路”的问题。
- 在核心滨江段沿驳岸法线外推 `0.45 m` 批量生成实例化护栏立柱（`InstancedMesh`）与加性混合岸灯（`THREE.Points` + `AdditiveBlending`），极低面数即可显著拉高夜景临场感。
