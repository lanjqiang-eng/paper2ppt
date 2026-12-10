# paper2ppt

把科研论文整理成可逐图核查的中文精读 PPT。每张图先说明怎么看，再按面板总结正文里的实验发现。演讲者备注保留原文位置，末页列出图表覆盖情况与缺失附件。

## 多篇论文与 Obsidian

日常用法：**这几篇都帮我过一遍，组会上讲，一篇一份，笔记放进我的 Obsidian 类器官目录。** 已安装旧版的客户端请从本仓库重新导入完整技能。首次归档需指定本机已有的库路径和库内目录，之后可复用。每篇有独立的 PPT、笔记包和任务状态；仅支持下载的客户端可交付每篇 ZIP。见[批量处理与归档](references/batch-and-filing.md)。

## 跨平台标准构建

WorkBuddy、豆包、Kimi 和 Codex 中的执行环境使用同一套 Python 工具。下载完整目录后，按 [固定工具链说明](references/standard-build.md) 安装 requirements.txt 所列版本。只复制提示词无法运行工具链。

```text
用 paper2ppt 标准模式处理这篇论文，生成中文精读 PPT 和 Obsidian 知识包；先运行 doctor 与 inspect，核对原文后使用 build --mode both，完成时列出图表覆盖情况及未验证项。
```

## 一句话安装

选择自己的平台，复制对应指令一次。若客户端要求上传或确认，请按界面操作。

### WorkBuddy

```text
请帮我导入 paper2ppt 自定义技能，技能包是 https://github.com/lanjqiang-eng/paper2ppt/archive/refs/heads/main.zip，如需手动上传，请引导我进入「专家·技能·连接器 → 技能 → 添加技能 → 上传技能」，完成后确认它出现在「已安装」中。
```

### 豆包工作

```text
请从 https://github.com/lanjqiang-eng/paper2ppt 导入名为 paper2ppt 的个人技能，保留 SKILL.md、references 和 scripts 目录；如需本地文件，请打开技能导入入口并提示我选择技能包，完成后确认可在「更多技能」中调用。
```

### Kimi 网页版

```text
/skill-creator 请按 https://github.com/lanjqiang-eng/paper2ppt 中的 SKILL.md 创建名为 paper2ppt 的个人技能；如果读不到仓库，请提示我上传 SKILL.md 和 scripts/jats_index.py。
```

### Codex（带 skill-installer 的客户端）

```text
$skill-installer 请从 https://github.com/lanjqiang-eng/paper2ppt 的 main 分支安装 paper2ppt，技能路径为仓库根目录（.），安装名为 paper2ppt，完成后报告安装位置。
```

## 通用使用指令

上传论文 PDF 和已有补充材料，选择能导出 .pptx 的任务模式，再复制下面整行。

```text
用 paper2ppt 把这篇论文做成中文精读 PPT。覆盖全部主图、主表、附图和附表。每张图先解释怎么看，再总结正文中引用它的实验发现；涉及多个面板时，把结论对应到 A、B、C。原文位置放在演讲者备注，最后列出图表覆盖清单和缺失材料。
```

[下载技能 ZIP](https://github.com/lanjqiang-eng/paper2ppt/archive/refs/heads/main.zip) · [WorkBuddy 技能说明](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market) · [豆包工作介绍](https://www.feishu.cn/content/article/7677519271848610746) · [Kimi 技能说明](https://www.kimi.com/help/plugins-and-skills/what-are-skills) · [Codex 安装器说明](https://github.com/openai/skills/blob/main/skills/.system/skill-installer/SKILL.md)

## 已验证案例

Jacob 等关于胶质母细胞瘤类器官建库与 CAR T 评价的方法论文（Nature Protocols, 2020）生成了 21 页中文精读稿，涵盖 6 张主图、2 张编号主表和 3 张未编号配方表。多面板图保留全图并提供局部放大。正文引用的前作附图另行标明归属。[论文 DOI](https://doi.org/10.1038/s41596-020-0402-9)

## 全文引用索引

有 JATS XML 时，可在仓库根目录运行：

```sh
python3 scripts/jats_index.py article.xml > index.json
```

脚本依赖 Python 标准库，按 XML 对象 ID 汇总图注与引用段落。纯文本图号、跨面板引用、附表工作簿和 PDF 裁图由智能体结合原文核对。PPT 制作流程见 [SKILL.md](SKILL.md)。

## 保存到 Obsidian 或腾讯 ima

> 用 paper2ppt 把这篇论文做成中文精读 PPT，同时生成 Obsidian 和腾讯 ima 知识包，保留原图、逐面板结论、原文位置及缺失材料清单。

只想做笔记时，把要求改为「只生成知识包」。解压 ZIP，把整个论文文件夹放入 Obsidian 仓库，Markdown 通过相对路径引用同目录下 assets 文件夹中的图片。使用 ima 时，导入包内已嵌图的精读 PDF，按需再导入 Markdown。已手动安装旧版的客户端请更新整个技能目录。

## 图像质量核查

新版包含跨平台脚本 `scripts/figure_guard.py`。执行环境需要 PyMuPDF、Pillow 和 python-pptx。更新时导入完整技能包。用法与清单示例见 [图像质量说明](references/figure-quality.md)。

> 使用 paper2ppt 生成 PPT，运行 figure_guard.py 的 place 和 check，汇报全图数、原始像素、放置 PPI 和异常项。不能执行时说明哪些检查未完成。
