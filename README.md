# 城市沙盘 · City Sandbox

用 Codex 和 Blender，把你熟悉的一条街做成可以在浏览器里逛的三维沙盘。这个 Skill 会引导 Agent 从 OpenStreetMap 取得街区轮廓，参考实拍或图纸制作地标，再把模型放回原址。你可以把视角拉近到建筑入口，绕到另一侧，也可以切换昼夜、回到城市全景。

## 安装到你的项目

**用 Git 安装**　打开终端，进入准备制作沙盘的项目根目录，执行以下命令。Git 会创建所需的上级目录。

```sh
git clone https://github.com/Kyrie11123/city-sandbox.git .agents/skills/city-sandbox
```

**下载 ZIP 安装**　在本仓库页面选择 **Code → Download ZIP** 并解压。打开解压后直接包含 `SKILL.md` 的文件夹（默认分支为 `main` 时通常叫 `city-sandbox-main`），将这个文件夹改名为 `city-sandbox`，放进目标项目的 `.agents/skills/`。如果上级目录还不存在，先创建。

两种方式安装后，都可以在目标项目中找到 `.agents/skills/city-sandbox/SKILL.md`。在该项目打开一个新的 Codex 会话，输入 `$city-sandbox` 即可选择。如果使用其他 Agent，见[安装与调用](安装与调用.md)。

## 准备建模工具和参考图

1. 在电脑上安装 Blender，并安装、连接适配你的 Agent 的 **Blender MCP**。打开一个新 Blender 工程，让 Agent 读取当前场景、创建一个 1 米参照物并回读尺寸，确认它能操作你的 Blender。[连接与自检](references/blender-mcp.md)
2. 为第一座地标准备两张看得清轮廓的参考图，例如正面和街角的实拍。你可以使用有权使用的照片或图纸，也可以选择即梦、火山方舟 Seedream 或其他支持参考图的图像 API。具体工具和凭据由你选择、配置。[参考图准备方法](references/image-providers.md)

## 第一次可以这样问

把例子中的街区、地标和照片换成你自己的，直接发给 Codex。

> 使用 $city-sandbox，帮我做广州越秀区中山纪念堂周边的三维沙盘。我有两张自己拍的照片，一张正面、一张侧面。先做纪念堂和附近两个路口，让我看一圈地标的独立环绕，再看它放回街区后的样子。最后交付可以在我的电脑上双击打开的 HTML，我希望能旋转、缩放、切换昼夜并回到全景。

如果你只知道想做哪个城市，也可以让 Agent 根据用途推荐一个起步街区。后续做地标精模、材质或网页交付时，可以分别取用[分阶段创作提示词](prompts/creation-prompts.md)。

本仓库的 Skill 文档和模板采用 [MIT License](LICENSE)。使用地图、照片或图纸制作自己的作品时，按各素材来源的许可和署名要求处理。
