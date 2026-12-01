> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 拍卖撤单索引发布台

拍卖行索引值班员用它处理撤拍和改版的拍品目录流，取得可回滚的目录索引代际切换指令。处理迟到撤拍、披露级别和双版本索引差异，校验覆盖损失和回退可用性后签发切换指令。

## 启动与演示

```bash
docker compose up -d --build --wait
docker compose exec -T app python -m rebuild_console.cli switch-lot-index --summary
docker compose exec -T app python -m rebuild_console.cli switch-lot-index --case exception --summary
docker compose exec -T app python -m rebuild_console.cli inspect auction_ingress
docker compose exec -T app pytest -q
```

- 接口文档 `http://127.0.0.1:18270/docs`
- 工作台 `http://127.0.0.1:18270/`

调用 `/api/scenarios/regular` 或 `/api/scenarios/exception` 取业务单据，将其中的 `values` 原样 POST 到 `/api/run`。单独执行阶段时，可在接口文档里查看阶段契约。

CLI 的 `--input` 支持 JSON 文件与标准输入 `-`。`--stop-at` 可以在任一阶段停算。可将完整输出保存到文件，再执行 `verify <决策单路径> --input <原单据路径>` 核对。

出新版索引时，`result.handoff` 会交接旧图录发出的检索链接（`legacy_links`）：按拍品标识找回仍可公开的拍品，原词在新版改指别的拍品时也不改道；收回披露权限的词条不再命中对应拍品。旧链接以当前安装代际（`rollback_generation`）核验，索引更新后旧交接结果记为 `stale`，需随新代际重新交接。当前索引找不齐应保留的拍品时，决策为 `HOLD_INDEX_ALIAS`，`change_set` 为空。

[业务规格](docs/SPEC.md)
