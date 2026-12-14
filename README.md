# drillproof

backup restore drill verifier。零依赖 Python 3.10+；text/json 双出口共用同一份 Report；每条结论带可复核证据。

## 三步跑通

```bash
cd drillproof
python -m pip install -e .
python -m drillproof --manifest config/example.json --drills config/drills.jsonl
python -m drillproof --manifest config/example.json --drills config/drills.jsonl --format json
python -m drillproof --manifest config/example.json --drills config/drills.jsonl --fail-on critical
```

## 设计要点

- A backup counts as proven only when a passing drill also meets RTO and RPO.
- Failed drills are critical even if an older passing drill exists.
- The SHA-256 chain covers proven backup+timestamp pairs in sorted order.

## 输出契约

- 零命中必须写 note，明确「未命中 ≠ 安全」。
- 解析失败写 errors，不静默跳过。
- `--fail-on` 控制退出码；`none` 恒为 0。

## 许可

MIT
