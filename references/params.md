# `pink-year-pinboard` 参数与配置说明

本文件规定 `scripts/render.py` 接受的完整 JSON 参数、10 相框排布逻辑、错误码与随包资产清单。

## 1. JSON 字段规范

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| `photos` | `string[]` | 是 | — | 1～10 张照片的工作区相对路径；不足 10 张时自动循环填充并微调裁切焦点与景别。 |
| `text` | `string[]` | 否 | 见下方默认值 | 8 项文案，默认纯英文（仅用户明确要求时支持中文兜底）：前 7 项为蓝色小标签（第 1 项逆时针 90° 竖排），第 8 项为中央手写主标题；亦支持独立字段 `tags`（7 项）与 `title`。 |
| `focus` | `number[][]` | 否 | 默认 `[0.50, 0.35]` | 逐图归一化取景焦点 `[fx, fy]`（0～1），偏上取景以防裁切人像头部。 |
| `palette` | `object` | 否 | `{"paper":"#ffd5ed","ribbon":"#e573ac","text":"#2354a0","pins":["#2354a0","#fff8ab","#ef5196"]}` | 粉色纸底、绕线、标签文字与三色光泽圆图钉色板。 |
| `width` / `height` | `integer` | 否 | `1080` / `1350` | 输出 PNG 尺寸（4:5 竖版，对应 720×900 逻辑纸张 × 1.5）。 |
| `seed` | `integer` | 否 | `2026` | 确定性随机种子（控制纸底纤维与细粒纹）。 |
| `output_name` | `string` | 否 | `"pink_year_pinboard.png"` | 输出目录内的 PNG 文件名。 |

### 默认 8 组文案

- 7 条标签：`["#postcardsfromitaly", "#travel", "#summertime", "#roma", "a week in the sun", "the light of the city", "#memories"]`
- 中央主标题：`"The best way to spend the day."`

## 2. 10 格相框槽位（720×900 逻辑纸张）

按 `photos` 顺序依次填充：
1. 左上 `(53, 142, 185, 183)` · 蓝钉
2. 顶中 `(264, 51, 149, 152)` · 黄钉
3. 右上竖 `(457, 73, 152, 174)` · 黄钉（左侧配竖排第 1 标签）
4. 中上 `(264, 234, 150, 145)` · 粉钉
5. 右中横 `(435, 271, 252, 168)` · 蓝钉
6. 左中 `(53, 380, 150, 145)` · 黄钉
7. 中右宽 `(361, 486, 251, 134)` · 粉钉（位于中央主标题下方）
8. 左下大 `(31, 575, 257, 191)` · 蓝钉
9. 底中 `(316, 685, 190, 175)` · 粉钉
10. 右下 `(525, 644, 175, 171)` · 黄钉

## 3. CLI 调用与 stdout 返回

```text
python3 '<包路径>/scripts/render.py' --out '<输出目录>' --config-json '{"photos":["input/1.jpg","input/2.jpg"],"title":"The best way to spend the day."}'
```

同时支持 `--config <path>`（或 `--config -`）。成功时 `stdout` 输出单行 JSON：

```json
{
  "status": "success",
  "artifact": {"relative_path": "out/pink_year_pinboard.png", "format": "png", "width": 1080, "height": 1350},
  "checks": {"glyph_coverage": "ok", "external_network_urls": 0},
  "visual_review": "not_performed"
}
```

## 4. 常见错误码与内置字体许可

- `INVALID_CONFIG_JSON` / `MISSING_PHOTO` / `PHOTO_NOT_FOUND` / `PHOTO_DECODE_ERROR`：核对 JSON 语法及所有照片相对路径后最多修正重跑 1 次。
- 内置字体 `assets/fonts/LaBelleAurore.ttf`、`assets/fonts/Inter-SemiBold.ttf`、`assets/fonts/ZCOOLKuaiLe-Regular.ttf`（仅在用户明确指定中文文案时的字形兜底）均采用 SIL Open Font License 1.1（完整协议见 `assets/fonts/OFL.txt`）。
