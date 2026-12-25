# drillproof


[![ci](https://github.com/xuange-hu/drillproof/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/xuange-hu/drillproof/actions/workflows/ci.yml) [![v1](https://img.shields.io/badge/tag-v1-blue)](https://github.com/xuange-hu/drillproof/releases/tag/v1)

backup restore drill verifier。零依赖 Python 3.10+；text/json 双出口共用同一份 Report；每条结论带可复核证据。

## 三步跑通

```bash
cd drillproof
python -m pip install "drillproof @ git+https://github.com/xuange-hu/drillproof@v1"
python -m drillproof --manifest config/example.json --drills config/drills.jsonl
python -m drillproof --manifest config/example.json --drills config/drills.jsonl --format json
python -m drillproof --manifest config/example.json --drills config/drills.jsonl --fail-on critical
```

第一条命令输出：

```text
drillproof report
  backups     : 2
  drills      : 2
  proven      : 1
  proof       : 4df227ec992e3a7f356b69f5b245f2271887ada4ca02a95068a5c977acf78c01
  findings    : 1
  [critical] DR005 drills.jsonl:2 failed drill
             evidence: backup=archive result=fail
  note: proof covers drill records only, not actual bytes restored
```

## 设计要点

- A backup counts as proven only when a passing drill also meets RTO and RPO.
- Failed drills are critical even if an older passing drill exists.
- The SHA-256 chain covers proven backup+timestamp pairs in sorted order.

## 输出契约

- 零命中必须写 note，明确「未命中 ≠ 安全」。
- 解析失败写 errors，不静默跳过。
- `--fail-on` 控制 findings 退出码；`none` 对 findings 恒为 0；解析或 I/O 错误固定退出 2。

## 许可

MIT
