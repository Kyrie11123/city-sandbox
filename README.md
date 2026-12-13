# 城市沙盘 · Astra

**用 Blender 制作可编辑的真实城区与穿越机影片。** 当前版本为 1.2，面向 GPT-6.3 Astra 的项目级 Skill。

| 想要的作品 | 对应分支 | 调用名称 |
| --- | --- | --- |
| 原生 Blender 场景、离线渲染、航拍视频 | [astra · 当前版本](https://github.com/Kyrie11123/city-sandbox/tree/astra) | `$city-sandbox-astra` |
| 浏览器交互、自由漫游、日夜切换与离线 HTML | [main · 交互版](https://github.com/Kyrie11123/city-sandbox) | `$city-sandbox` |

两个版本可以装进同一项目的不同文件夹。这个分支包含创作流程和 7 个检查、构建脚本。地理数据、单体模型、材质、字体、配乐与视频需要按项目另行准备。模型和思考强度由使用端选择。

## 复制一句话安装

把这段话发给能操作你项目文件的 Agent。

```text
请把 https://github.com/Kyrie11123/city-sandbox.git 的 astra 分支安装到当前项目的 .agents/skills/city-sandbox-astra/。保留原版 city-sandbox。核对 SKILL.md 的 name 为 city-sandbox-astra，检查 scripts 和 references 是否齐全，确认本机 Blender、Python 和 FFmpeg 的可用情况，然后给我一条城市穿越机示例。
```

也可以直接[下载 Astra 分支 ZIP](https://github.com/Kyrie11123/city-sandbox/archive/refs/heads/astra.zip)。解压后将含 `SKILL.md` 的文件夹放进项目的 `.agents/skills/` 下，目录名为 `city-sandbox-astra`。不要把外层压缩包目录再套一遍。若当前会话未发现新 Skill，在项目中重新打开会话。

使用 Git 时从目标项目根目录执行以下命令。已安装的项目先检查本地改动，再决定怎样更新。

```sh
git clone --single-branch --branch astra --depth 1 https://github.com/Kyrie11123/city-sandbox.git .agents/skills/city-sandbox-astra
```

## 第一条片子

先选一小片有地标、普通建筑和生活场景的街区。把样例里的地点、主角、方向和时长换成你想拍的内容。

```text
请使用 $city-sandbox-astra，以全域高精度模式重建上海陆家嘴核心区约 1 平方公里，交付可编辑的 Blender 工程和 15 秒白天穿越机视频。原生 2560×1440、30 帧每秒，连续飞行，不插帧。

从江面入场，掠过东方明珠，俯冲到明珠环和世纪大道，再沿金茂大厦、环球金融中心与上海中心爬升。比选收尾机位，最后一秒放缓，让四座地标和黄浦江尽量同时可读。地标出场时用对应建筑轮廓做图标，配合清晰的艺术字名称，留出冠部、开口和视线。

先核查地图、楼高与实景，单独确认公园设施、篷顶、历史建筑和桥面。地标逐栋建模，普通楼依据用途和面宽做入口、转角、窗格及楼顶设备，树木区分树形和枝叶层次。检查航线外的背面与街面。只用有权使用的资料，保留推定记录，不生成贴图。

先用交付分辨率试拍最难的连续段，自行修正行人滑步、车船运动、树冠或桥面闪烁、遮挡与文字冲突，再完成全片。保留逐帧续渲清单，分别报告技术检查、画面判断和仍未验证的地方。默认本机执行。
```

如果只需要模型，写明街区边界、要近看的地点和视距，要求交付可编辑场景及多方向检查图即可。

## 需要什么环境

- 能读写项目文件、运行脚本和调用 Blender 的 Agent。可直接用 Blender 后台模式，已配置 Blender MCP 时也能操作当前场景。
- 白模工具使用外部 Python，准备 Shapely 2.1+ 和 GEOS 3.10+。PNG 完整性检查用 Pillow。带 `bpy` 的脚本使用 Blender 内置 Python。具体命令与文件格式见下表。
- 出片建议准备 FFmpeg 和 FFprobe。高分辨率序列需预留磁盘空间。先以本机试渲计时估算，不预设云端权限、显卡型号和渲染速度。

## 1.2 的工作顺序

| 环节 | 该看什么 | 工具与说明 |
| --- | --- | --- |
| 地理与用途 | 轮廓和地坪是否对齐，篷顶是否被当成高楼 | [地理准备](references/geodata.md) · [用途筛查](scripts/context_audit.py) |
| 白模 | 高度来源、内院、部件和重复体量 | [整理](scripts/prepare_blocks.py) · [构建](scripts/build_blocks.py) |
| 深化 | 地标、周边楼群、绿化与桥路是否在多个角度成立 | [建模准则](references/modeling.md) · [镜头检查](scripts/shot_budget.py) |
| 动态 | 人有没有迈步、船有没有向前航行、动作跟环境能否对上 | [首版试拍](references/first-pass.md) · [动作核查](scripts/motion_audit.py) |
| 交付 | 工程能否重开、无损帧能否续渲、压缩后是否稳定 | [出片与续渲](references/film.md) · [工程检查](scripts/scene_audit.py) · [逐帧核验](scripts/frame_audit.py) |

[Skill 入口](SKILL.md) · [跨城市复用经验](references/nanshan.md) · [MIT 许可](LICENSE)

仓库的 MIT 许可适用于这里的工作流与代码。外部数据、建筑实景、字体、音乐等应分别核对使用许可和署名要求。
