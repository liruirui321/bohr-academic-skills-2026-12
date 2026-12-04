# Synthetic Walkthrough (`challenge-80dd5ddc` — v2.0.0 Research Knowledge-Base QA)

> **Synthetic Example Only / 仅供流程示意（100% 合成数据，非正式测试案例）**

## 1. Synthetic Input Layout / 合成输入目录
- `/input/notes/protocol_v1.md` (`v1`, annealing temperature: `450 C`)
- `/input/notes/protocol_v2.md` (`v2`, annealing temperature: `520 C`)
- `/input/notes/protocol_v2_copy.md` (exact SHA-256 duplicate / alias of `v2`)
- `/input/notes/lab_notes_cn.md` (中文实验记录：`"催化载体采用介孔二氧化硅 SBA-15"`)
- `/input/case.json`: `case_id="SYN-KB-01"`, asking:
  - `Q-001`: What annealing temperature is specified across versions? (`conflicting_sources`, citing `v1` and `v2`)
  - `Q-002`: 催化载体使用什么材料？ (`supported`, CJK BM25 hit in `lab_notes_cn.md`)
  - `Q-003`: What XRD instrument serial number was used? (`insufficient_evidence_in_kb`, specifying missing lab instrument log)

## 2. Commands / 执行命令
```bash
python3 -B /skills/weekly-skill/scripts/index_and_query_kb.py \
  --input-dir /input \
  --out /app/work/kb_index.json \
  --md-out /app/work/kb_report.md

python3 -B /skills/weekly-skill/scripts/validate_kb_qa_output.py \
  --case-json /input/case.json \
  --index-json /app/work/kb_index.json \
  --out-dir /app/output \
  --out /app/work/validation_report.json
```

## 3. Expected Output Behavior / 预期输出特征
- `kb_index.json` identifies `duplicate_groups`, `alias_equivalence_map`, `version_families[].numeric_diffs` (`450 C` vs `520 C`), CJK+EN top passages, and `likely_unanswerable_in_kb: true` for `Q-003`.
- `validate_kb_qa_output.py` exits `0` with `"critical_errors": []` and `"warnings": []` on [synthetic_result_sample.json](synthetic_result_sample.json).
