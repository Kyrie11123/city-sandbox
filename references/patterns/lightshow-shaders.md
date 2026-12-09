# 整城同步灯光秀着色器范式（源自深/沪/杭三城）

将全城数千栋建筑连成一场连续的夜间灯光秀，核心原则是：**整城共享同一条循环时间轴与世界空间波前场（按米计算），每栋楼再按自身用途与立面构造（檐线、转角、楼层腰线、竖梃、窗格）作出局部响应**。不要给每栋楼写独立的随机闪烁定时器。

> 完整跑通的实机源码见参考仓库：`src/district-light-score.js`（深圳）、`src/shanghai/bund-show.js`（上海）、`src/hangzhou/city-show.js`（杭州）。

---

## 1. 世界空间波前场（48 秒无缝循环）

用 `mod(seconds, 48.0)` 驱动 4 个平滑过渡的乐章（如冷青潮汐 → 珊瑚/霓虹 → 琥珀金 → 合奏收尾），波前相位按建筑的世界坐标（单位：公里）和沿江/沿街方向投影计算，确保相邻建筑之间能看到肉眼连贯的光浪推进：

```glsl
// 锐利前沿 + 宽尾迹：波峰扫过后留下渐暗余韵，避免整城像频闪灯
float cityFront(float phase) {
  float x = fract(phase);
  return smoothstep(0.035, 0.18, x) * (1.0 - smoothstep(0.28, 0.82, x));
}

// metres: 建筑局部米制坐标 (world.xz); seconds: 统一演出时钟
// 返回 4 通道权重: (主冷青, 暖金, 霓虹/珊瑚, 碧青/辅色)
vec4 cityLightChannels(vec2 metres, float seconds) {
  float t = mod(mod(seconds, 48.0) + 48.0, 48.0);
  vec2 p = metres * 0.001; // 换算为公里，波前跨度以公里计

  // 沿河/沿海岸主轴 + 跨江轴 + 径向环，加小幅正弦弯曲让波前更自然
  float along  = dot(p, vec2(0.84, 0.39)) + 0.30 * sin(p.y * 0.64);
  float across = dot(p, vec2(-0.54, 0.86)) + 0.35 * sin(p.x * 0.57);
  float radius = length(p);

  // 4 个乐章平滑接力，总和恒为 1
  float ch2    = smoothstep(10.7, 14.1, t) * (1.0 - smoothstep(23.1, 27.5, t));
  float ch3    = smoothstep(23.1, 27.5, t) * (1.0 - smoothstep(36.9, 40.7, t));
  float finale = smoothstep(36.9, 40.7, t) * (1.0 - smoothstep(45.1, 48.0, t));
  float tide   = 1.0 - ch2 - ch3 - finale;

  float wOut = cityFront(t / 3.0 - radius / 3.80 + 0.16);
  float wLng = cityFront(t * 0.25 - along / 2.60 + 0.08);
  float wCrs = cityFront(t / 3.0 - across / 2.40 + 0.34);
  float wRet = cityFront(t / 3.0 + radius / 3.10 + 0.19);

  return vec4(
    tide * (0.08 + 1.05 * wOut) + finale * (0.10 + 0.85 * wRet),
    ch3  * (0.10 + 1.15 * wLng) + finale * (0.12 + 0.90 * (1.0 - wRet)),
    ch2  * (0.06 + 0.95 * wCrs),
    tide * 0.25 * (1.0 - wOut)  + finale * 0.40 * wCrs
  );
}
```

### 跨城地貌适配技巧
- **海湾/向心城市（深圳模式）**：以核心湾区为原点，用 `radius` 做潮汐扩散，搭配斜向扫掠。
- **大江两岸对岸应答（上海/杭州模式）**：把建筑坐标旋转到沿江/跨江坐标系，加入 `0.5 + 0.5 * cos(6.283 * (t/4.0 - along/2.5))` 做两岸交替呼吸，让浦东与外滩、钱江新城与奥体产生“你亮我应”的节奏。

---

## 2. 按建筑用途区分立面灯具（防闪烁 + 层次感）

同一束光波扫过不同建筑时，必须按建筑类型（`f`: 0=超高写字楼，1=住宅，4/5=公建，6=历史保护建筑）输出完全不同的发光几何，并用 `fwidth()` 做屏幕空间抗锯齿，防止远处移动镜头时细灯带剧烈闪烁：

```glsl
// 能量守恒像素级抗锯齿灯带蒙版（避免远景细灯带在移动时忽明忽暗频闪）
float crispStrip(float dist, float halfWidth, float pixelSize) {
  float p = max(0.16, pixelSize * 1.25);
  float cov = 1.0 - smoothstep(max(0.0, halfWidth - p * 0.5), halfWidth + p * 0.65, dist);
  return cov * clamp((halfWidth * 1.35) / max(halfWidth * 1.35, p * 0.75), 0.38, 1.0);
}

// 全城共同参与的建筑电路继电器：
// 关键原则：不要把占城市 70% 的住宅/城中村压暗到 0.05！让所有建筑共同参与流灯，
// 通过亮度主次（CBD/地标 0.85–1.30 > 住宅/商业 0.55–1.02 > 城中村 0.48–0.85）拉开立体层次。
float buildingCircuit(float kind, float seed, vec2 worldXZ, float seconds) {
  float fixture = fract(seed * 31.217 + 0.37);
  float load = kind < 0.5 ? mix(0.84, 1.28, smoothstep(0.10, 0.80, fixture)) // CBD 写字楼主角
             : kind < 1.5 ? mix(0.54, 0.94, smoothstep(0.12, 0.84, fixture)) // 高层住宅同步流灯
             : kind < 2.5 ? mix(0.64, 1.02, fixture)                         // 骑楼与临街商业
             : kind < 3.5 ? mix(0.48, 0.84, fixture)                         // 高密城中村点阵光潮
             : mix(0.62, 0.98, fixture);                                     // 低密公建与文化区
  float relay = cityFront(seconds / 4.0 - dot(worldXZ, vec2(0.00088, 0.00058)) + 0.10 * fixture);
  return load * mix(0.24, 1.0, relay);
}
```

### 实战避坑要点
1. **顶点算波前、片元算灯具 + 必配 5-Pass 光学辉光 Bloom**：在顶点着色器计算宏观波前 `cue`，片元叠加檐线 `eave`、转角 `corner`、竖梃 `ribs`、楼层带 `rail` 与**真实米制屋顶外框灯条**，最终通过 1/5 分辨率 5-Pass 叠加光学辉光（`cityLightHalo`）产出真实夜景空气感，绝不做干瘪无辉光的贴片发光。
2. **乐章色相分离，杜绝“混光发白”**：当一个乐章包含两种主色（如冰青 + 珊瑚红、或青蓝 + 琥珀金）时，必须用 `smoothstep(0.18, 0.82, wave)` 将两种颜色分流到不同岸线或交替波段，严禁等权相加导致高光区发白过曝；仅对古塔/历史保护建筑做克制暖金洗墙。
3. **保留“非演出基础夜灯”与抗闪烁窗格淡出**：逐窗 `floor(lattice)` 随机亮暗必须在 `smoothstep(0.16, 0.62, max(fp.x, fp.y))` 处提前过渡为大套间亮区与平滑均值，根治远景移动时的像素跳闪。
