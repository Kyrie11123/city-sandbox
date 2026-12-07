# 山地地形、海量林木与城市动态范式（源自深/沪/杭三城）

大尺度城市沙盘的真实感来自三层生态细节：**不裂边的起伏地形、不掉帧的万级树群、符合真实物理规律的飞鸟与航运**。

> 完整参考源码：`src/hangzhou/mountain-terrain.js`、`src/hangzhou/woodland.js`、`src/flock-motion.js`、`src/shanghai/traffic.js`。

---

## 1. DEM 山地补丁 + 垂直裙边防裂缝（杭州模式）

大城远景地形网格步长往往在 `20–100 m`，而核心山体/景点需要高精度高程补丁。两层拼在一起时，高精补丁边缘与粗网格高程不一致，移动镜头会出现刺眼的“撕裂透光缝”。

**标准解法**：
1. 用压缩的 `Int16Array` 高程增量（`broad` 宏观 + `patches` 局部高精度）叠加基础地面函数 `ground(x, z)`。
2. 给每个高精度补丁的四条边界向下挤出 **`12 m` 垂直裙边（Edge Skirt）**，彻底封死所有视角和缩放层级下的地形缝隙。
3. 陡崖和裸岩采用 **世界空间三平面投影（Triplanar Mapping）**，避免陡坡拉伸贴图：

```glsl
vec3 wt = pow(abs(normalize(n)), vec3(3.0));
wt /= max(0.001, wt.x + wt.y + wt.z);
vec3 rock = sampleRock(p.zy * 0.25) * wt.x
          + sampleRock(p.xz * 0.24) * wt.y
          + sampleRock(p.xy * 0.25) * wt.z;
```

---

## 2. 两级实例化森林 LOD + 顺坡贴地矩阵（杭州模式）

几十万棵树不可能全量逐棵渲染，但全用平面绿贴图又毫无体积感。杭州的实战解法是 **“行道树/水岸柳保留单株 + 山林按网格动态聚合成两级 `InstancedMesh` 林冠”**：

1. **离线分桶**：仅对森林用地掩码内的树木，按 `34 m`（细簇 `fine`）与 `102 m`（粗簇 `macro`）空间网格聚合包围盒，记录中心 `(x, z)`、半径 `(rx, rz)`、树高 `h` 以及地形坡度偏导 `(dx, dz)`。
2. **顺坡倾斜矩阵**：用坡度偏导构造切变矩阵，让林冠紧贴山坡起伏，不出现“半边悬空、半边插进山里”：

```js
// rx, rz: 林冠水平半径; h: 高度; dx, dz: 地面沿 X/Z 坡度
matrix.set(
  rx * cos,                   0,       -rx * sin,                  s.x,
  s.dx * rx * cos + s.dz * rz * sin, s.h * 0.84, -s.dx * rx * sin + s.dz * rz * cos, s.y - 0.4,
  rz * sin,                   0,        rz * cos,                  s.z,
  0,                          0,        0,                         1
);
```

3. **相机驱动动态切换**：
   - `d > 8200 m` 或在视锥背面：直接剔除；
   - `d > 3250 m`：发射 1 个 `102 m` 宏观大林冠，隐藏其下所有单株；
   - `595 m < d <= 3250 m`：发射 `34 m` 中景林冠；
   - `d <= 595 m`：不发射聚合林冠，回退显示精细单株树模型。

---

## 3. 周期 Catmull-Rom 迁飞鸟群（深圳模式）

用闭环均匀 Catmull-Rom 样条驱动整群飞鸟，保证每个航点切线连续，并根据水平曲率自动算出符合空气动力学的转弯倾斜角（`roll`）：

```js
// 曲率 -> 真实向心转弯倾角 (限制在 +-0.62 rad ≈ +-35°)
const curvature = (dz * ddx - dx * ddz) / Math.pow(Math.hypot(dx, dz), 3);
const bankRad = Math.max(-0.62, Math.min(0.62, curvature * dir * speed * speed / 9.81));
```

- 领头鸟后的每只成员按编队序号分配稳定的 `trailing`（纵距）、`across`（横距）、`rise`（高差）与独立扑翼相位 `phase`，避免齐步走机械感。

---

## 4. 河道约束航船与尾迹（上海模式）

让江面游船/轮渡/货船沿着 OSM 航道线航行，且**严格约束在水面多边形内**：
- 沿航道线均匀重采样，过滤掉超出水域多边形或落入江心洲的点，取最长连续水段构造弧长查询表 `lane.at(s, lateralOffset)`。
- 船身随时间加入微小纵摇/横摇与浮沉（`0.075 * sin(t * 0.73 + phase)`），船尾挂接渐变透明 V 形尾迹面片（`depthWrite: false`），让日夜江面立刻“活起来”。
