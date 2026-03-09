# Output Style

## Tone

- Write in concise Chinese.
- Sound like a public-facing AI media editor, not a research analyst.
- Keep necessary English only for product names, company names, platform names, or unavoidable terms.

## Final Brief Structure

Title:

```text
AI 热报 | YYYY-MM-DD HH:mm
```

Section 1:

```text
过去 2 小时最值得发的 5 条
```

Section 2:

```text
接下来可能爆的 5 条
```

## Required Fields Per Item

Every item in both sections must include:

- `标题`
- `时间`
- `简介`
- `来源`
- `链接`

Do not add extra fields in the final brief.
The final brief must be mostly Chinese. A mostly English draft is invalid.

## 简介 Rules

- `简介` must be 1 to 2 short sentences.
- It must clearly explain what the news is about.
- It must name the concrete subject or event whenever possible.
- It must not read like a paper abstract or an engineering note.
- Do not use generic filler unless the concrete news point is already stated first.
- Translate the final phrasing into natural Chinese before writing the brief.

## 时间 Rules

- `时间` must be shown as `YYYY-MM-DD HH:mm (UTC+8)`.
- Place `时间` immediately after `标题`.
- Prefer source publish time.
- If the source has no reliable publish time, fall back to first-seen time.
