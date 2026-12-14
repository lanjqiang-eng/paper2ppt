# paper2ppt

把单篇论文或整个文件夹做成中文精读 PPT，按主要研究模型生成可检索的 Obsidian 文献库。每篇论文独立保存，图表解读和原文位置同时出现在笔记与 PPT 备注中。

[下载完整技能包](https://github.com/lanjqiang-eng/paper2ppt/archive/refs/heads/main.zip) · [工作流与模型接口](references/collection.md) · [分类配置](references/topics.json) · [高清图质检](references/figure-quality.md)

## 复制一句话试用

将对应的一行发给能运行本地脚本的智能体，如 WorkBuddy 或 Codex。仅支持上传的宿主可用完整压缩包，无法直写本机时选择便携库。

### 1　安装

```text
请从 https://github.com/lanjqiang-eng/paper2ppt 安装完整的 paper2ppt 技能，在独立 Python 3.12 环境中按 requirements.txt 安装依赖，运行 python scripts/paper2ppt.py doctor 和 python scripts/collection.py --help，报告实际验证结果。
```

### 2　更新

```text
请把已安装的 paper2ppt 更新到 https://github.com/lanjqiang-eng/paper2ppt 的 main 最新版，先备份本地修改，保留我的文献库、阅读清单、分类配置、适配器和批次进度，更新依赖后运行 doctor 并验证文件夹入口。
```

### 3　单篇解读

含 Obsidian

```text
用 paper2ppt 精读这篇论文，先让我选择 Obsidian 库，再生成高清中文 PPT 和图文笔记，按主要模型直接归档并更新阅读清单和专题索引。
```

仅 PPT

```text
用 paper2ppt 把这篇论文逐图逐面板讲清楚，只做高清中文 PPT，备注写原文位置，最后列出覆盖清单和缺失材料，不写入 Obsidian。
```

### 4　多篇文献解读及归档

```text
用 paper2ppt 处理整个文件夹，先让我选 Obsidian 库和 PDF 目录，递归扫描并去重、配对补充材料，每篇出一份高清中文 PPT 和笔记，按主模型归档，关联其他专题，写带文献链接的专题综述，更新阅读清单并报告失败和缺失项。
```

续跑

```text
用 paper2ppt 继续上次的批次，复用原来的工作目录和文献库，跳过已完成论文，优先修复失败项，接着处理其余论文，最后重建专题索引。
```

### 5　旧库图片混用或重名

```text
请将 paper2ppt 更新到 https://github.com/lanjqiang-eng/paper2ppt 最新版，先让我选已有的 Obsidian 库，运行 scripts/repair_images.py 只读检查。按原始 PDF 和图片指纹核对，使用 --verify-pdf --apply 备份并修复能确定归属的旧图和链接。保留我的文字和旧附件，最后复查，报告修复篇数、恢复图片数、跨论文重复图片和待核对项。
```

新图片的文件名包含论文指纹、图表编号、顺序和图片内容指纹。文件夹中的 image-map.json 记录每张图应出现的章节、相对路径和完整 SHA-256。旧库需要单独执行上面的修复指令。缺少可核实来源的条目会列入待核对清单。[图片修复说明](references/figure-quality.md)

## 如何查看成果

打开库内 **文献库/文献索引.md**，可以按作者、年份、论文题名和主题浏览。**论文阅读清单.md** 汇总已登记篇数，**文献题录.ris** 可导入 EndNote。题录仅包含已核实的作者，默认至少保留首位署名人。

例如一项以共培养为主要模型、同时有临床队列验证的研究，存放在「肠癌类器官研究/共培养」。队列专题通过链接引用同一份笔记。专题按实际收录的论文建立，层级和关键词均可调整。

- 文件名采用 `作者_年份_题目或概要_短编号`，同一篇的 PDF、PPT、笔记同名，附图和附表随文保存。
- 先选库再扫描。工作区放在输入文件夹之外。无本地库时用便携库，保留完整目录和隐藏的管理记录。
- PDF 原图优先按实际绘制对象提取，复合图默认 360 DPI 整体渲染。新入口要求每张图在幻灯片中的有效分辨率达到 200 PPI，检查完整性、位置、裁切、字节和笔记配图。源图低清风险另行标记，仍需对照原页确认完整性。
- 批次保存分拣、解读、构建和归档状态。宿主可按批次续跑，执行中断时不会在后台自行唤醒。
- 智能体阅读全文、配对附件、判断主要模型和核实证据。Python 负责可重复的工作。命令行 scan 只盘点，run 消费核实后的登记表。需要自动调用其他模型时，可接入指定的本地适配器，沿用同一套检验。

## 脚本入口

```sh
python -m pip install -r requirements.txt
python scripts/paper2ppt.py doctor
python scripts/collection.py scan "/PDF目录" "/独立批次目录" --vault "/已选的Obsidian库"
python scripts/collection.py status "/独立批次目录"
```

分组、解读、逐篇构建、续跑和专题综述见[完整示例](references/collection.md)。已有旧版登记表、ZIP、只做笔记或腾讯 ima 请看[兼容入口](references/batch-and-filing.md)与[构建说明](references/standard-build.md)。

## 实测范围

三篇既有论文用原 PDF 重新提取图片，复用已核对的解读记录，完成批量归档。共 89 页、39 张母图、72 次图片放置，显示分辨率均达到 200 PPI。一个复合图检测到两个低清图层并在质量记录中提示。111 个本地链接可解析。另测了重复件、附件配对、失败重试、单篇仅 PPT 和跨主题索引。测试在 Python 3.12 环境完成，宿主的目录权限和可运行时长仍取决于客户端。

## 已验证案例

Jacob 等关于胶质母细胞瘤类器官建库与 CAR T 评价的方法论文（Nature Protocols, 2020）生成了 21 页中文精读稿，涵盖 6 张主图、2 张编号主表和 3 张未编号配方表。多面板图保留全图并提供局部放大。正文引用的前作附图另行标明归属。[论文 DOI](https://doi.org/10.1038/s41596-020-0402-9)

## 全文引用索引

有 JATS XML 时，可在仓库根目录运行：

```sh
python3 scripts/jats_index.py article.xml > index.json
```

脚本依赖 Python 标准库，按 XML 对象 ID 汇总图注与引用段落。纯文本图号、跨面板引用、附表工作簿和 PDF 裁图由智能体结合原文核对。PPT 制作流程见 [SKILL.md](SKILL.md)。

## 其他客户端

- **WorkBuddy**　请导入 https://github.com/lanjqiang-eng/paper2ppt/archive/refs/heads/main.zip 的完整技能包，如需我选择本地文件请打开技能导入入口，导入后检查依赖并测试文件夹入口。
- **豆包工作**　请从 https://github.com/lanjqiang-eng/paper2ppt 导入完整技能，检查可否执行 Python 和访问本机目录，无法直接归档时请使用便携库。
- **Kimi**　请从 https://github.com/lanjqiang-eng/paper2ppt 导入 paper2ppt，保留全部脚本、配置和资源，无法运行固定工具链时请说明限制。
- **Codex**　使用 $skill-installer 从 https://github.com/lanjqiang-eng/paper2ppt 的 main 分支安装仓库根目录为 paper2ppt，检查依赖并运行 doctor。

客户端更新后需要重新加载新版技能。请按实际可用权限执行。仅复制说明文字的环境无法完成脚本构建。
