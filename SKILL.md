---
name: paper2ppt
description: 递归精读整个 PDF 文件夹，像 EndNote 一样分类管理，按主要模型归档到 Obsidian，生成逐图中文 PPT、专题索引与阅读清单。支持“整理这批文献”“把文件夹都读了”“更新文献库”“接着上次跑”“修复旧库串图或重名图片”等。Turn research papers and supplementary files into editable, figure-by-figure PowerPoint decks with original visuals, Chinese legends, panel-specific findings and traceable full-text evidence. Optionally preserve the analysis as Markdown with local figures for Obsidian or an illustrated PDF for Tencent ima. Use for one or many attached papers, journal club slides, or filing illustrated notes. Recognize ordinary Chinese requests such as “这几篇帮我过一遍，组会用”, “一篇做一份”, “图都讲一下”, “顺手放进我的黑曜石/Obsidian”.
---

# Paper2PPT

Produce the actual PPTX. Default to Chinese, 16:9, main items in paper order followed by Extended Data and supplements. Follow requested selections, language and templates. Use the bundled standard build in [standard-build.md](references/standard-build.md) for PPT and knowledge packages on every host. The agent prepares a reviewed register; the scripts own layout, placement, notes, export and structural validation.

## 选择入口

- 用户反馈旧笔记重复显示同一张图、插图混用、链接指错时，先按 [图片核查与修复](references/figure-quality.md) 执行 scripts/repair_images.py。已有归档要单独核查，常规 run 会跳过完成项。仅有截图时以用户提供的原文核对图号，区分已验证现象和本机待查原因。
- 新建归档必须使用脚本生成的独立图名、image-map.json 和本篇相对路径。批次结束运行图片核查，报告跨文献内容重复和无法验证的条目。禁止在整个库按相同图号或文件名搜索图片来填补缺失。
- 用户要求解读论文、处理文件夹、按主题归档、创建或续跑文献库时，优先读 [文件夹与单篇工作流](references/collection.md) 并执行 scripts/collection.py。单篇也适用。批量默认每篇一套 PPT 和 Obsidian 笔记。单篇只要求组会 PPT 时用 --ppt-only。需要归档时 **先提示并确认已选 Obsidian 库根目录，再开始扫描**。可复用用户已指定的位置，无法直写则先说明并提供便携库。用户明确不要 Obsidian 时不得写入配置的库。
- 扫描并核对全部输入，配对附件。对每篇依次 prepare、阅读全文、填写登记表并 run。模型负责解读与语义分类，脚本负责原图提取、构建、归档、去重和链接。按主模型归入一处，跨主题引用。批次完成后为多篇共用的专题写简短综合评述，通过 index --overviews 自动生成引文链接。检查任务状态，继续未完成任务直至均有结果或具体阻塞原因。使用 [登记表示例](assets/collection-example.json) 和 [分类配置](references/topics.json)。
- 已有旧版登记表、单独 ZIP、只做笔记、指定自定义路径或 ima 时，保留以下兼容入口。安装、更新时获取完整代码、依赖和资源，保留库和批次，运行 doctor 验证。

## Interpret the request and route every attachment

Infer outputs from the whole request and conversation, including follow-ups like “这两篇也一样”. Use Chinese figure-by-figure PPT for a paper presentation or group meeting, notes for a knowledge-only request, and both when slides and notes/filing are requested. Preserve explicit scope and exclusions. A skill name or template is optional. A general question about a paper can be answered directly.

For legacy batches and existing packages, follow [batch and filing](references/batch-and-filing.md). Enumerate every attachment before starting the first paper. Create one independent result and status per primary paper. Assign supplements using identifiers and contents. If a grouping is ambiguous, continue the identifiable papers and report the unresolved file. Default to separate outputs even for “都弄一下”; create a combined deck only when requested.

## Collect and index

1. Identify the article and version by DOI/title. Use supplied material first. When given an article link or incomplete supplements, check the matching publisher or PMC article's supplementary listing if accessible. Record missing files and still process available materials. Read supplied supplementary PDFs, spreadsheets (inventory each worksheet), DOCX and archive contents. Retain source filenames and DOI.
2. Build a working register of source, canonical printed label, type, panel, asset/page/sheet, caption, body mentions and final slide numbers/status. Keep Figure 1, Extended Data Fig. 1 and Fig. S1 distinct. Cross-check references against captions, supplementary contents and files in both directions. Track multiple tables within one file. Treat source data linked to a figure as supporting data unless separately labelled.
3. Prefer JATS/HTML figure assets, tables and linked cross-references. For JATS run `python scripts/jats_index.py article.xml > index.json` relative to this skill. The script yields tagged objects and paragraphs referring to their IDs. Supplement containers and text-only citations still require inspection. For PDF-only material extract page-aware text and render source pages. OCR image-only pages and verify uncertain labels visually.

## Extract evidence per item

- Prefer the publisher's full-resolution figure. Otherwise crop a rendered page at sufficient resolution to retain axis labels, panel letters, legends and scale bars. Inspect crop versus page; illustrations assembled from vector labels and raster layers require rendering together. Keep full multi-panel figure and add labelled detail slides when needed.
- Search the *whole* article for each identifier including abbreviations, ranges, grouped references and panel suffixes (e.g. “Figs. 2b–d and S3a”). Check textual mentions even with structured markup. Search supplement text when present. Exclude matches in bibliography and the object's own caption. Read the citing sentence, its paragraph and adjacent sentences when needed to resolve comparison, pronoun or method. Assign findings only to panels actually supported; explicitly identify evidence jointly attributed to several figures. Distinguish reported results from discussion hypotheses.
- For each evidence statement retain source section, page/paragraph or sheet/range, panel and a short identifying phrase where useful. If no independent textual mention exists, label “仅据图注” or “仅据表注”. Prefer “未报告” over guessed sample sizes, significance or causality. For organoid work preserve model, comparator, perturbation, readout and unit of replication when reported.
- Extract table headers, units, footnotes, group hierarchy and values; check against source. Use editable native tables where feasible. Split long tables with repeated headers. For large supplementary workbooks show schema, dimensions, labelled excerpt/selection rule, and link or deliver the original full table alongside the deck; avoid presenting a sample as the complete table. Keep supplementary files local when supplied privately.

## Compose and check

For every deck containing figures, follow [figure-quality.md](references/figure-quality.md). Place original masters with scripts/figure_guard.py and audit the saved PPTX against the expected placements before delivery. Apply the same masters to knowledge exports.

- Default to one figure/table per slide; split dense material. Use an evidence-supported headline, original graphic or table, short Chinese reading guide explaining panels/axes/groups, and 1–3 concise author findings with panel labels. Use editable text. Give an accessible citation in the footer (author, year, DOI or source filename, exact object). Put detailed paraphrased caption and evidence locators in speaker notes; use a continuation slide if notes are unavailable.
- End with a compact coverage index when processing the full paper. List slide numbers, missing or ambiguous items and unchecked source files. Keep working intermediates internal unless requested.
- Render the deck to preview at presentation size. Check margins, crop, legibility and retained labels. Reopen PPTX and verify notes and slide count; cross-check register versus deck, verify every numerical claim, figure number, source location and all spreadsheet excerpts. Report actual item coverage and unresolved items on delivery. If a check cannot be run, identify it.

## Knowledge-base export

When the user requests a knowledge package, follow [knowledge-base.md](references/knowledge-base.md) and run the bundled exporter on the reviewed register. Preserve figure, panel and evidence links across outputs.

### 阅读清单
为每篇论文在 evidence register 的 `bibliography` 中填写原文 `title`、第一署名作者 `first_author`、期刊或报告来源 `journal`、发表年份 `year` 和已核实的 `doi`。内置 build 和 batch 在每篇成品保存后更新同一份《论文阅读清单.md》。若有 --vault 或 PAPER2PPT_VAULT，写到该库根目录；否则用 PAPER2PPT_LIBRARY 指定的目录，默认 ~/.paper2ppt。用户问“读过多少篇”或“看阅读清单”时直接展示清单及总数。跨设备续用时携带同一份 Markdown。回填旧材料时核实成品及题录，调用 scripts/reading_list.py 的 record(meta, root)，同一 DOI 的多个版本计一次。未知字段写“待核实”。
