# システム構成と開発

[README](../README.md) · [導入・運用](setup.md) · [CHANGELOG](../CHANGELOG.md)

## 実行構成

EngineはCPUで動作し，4バックエンドを固定Gitサブモジュールとして管理します．voice-to-vrmaはEngine内のPythonライブラリ，他の3つは独立コンテナです．生成・認識・映像のHTTP APIは専用Composeネットワークに置き，SRTは映像バックエンドに直接送ります．

```mermaid
flowchart TB
    client["VRM client / WebConsole / MCP"] --> api["VRM-Motion-Engine :28003"]
    subgraph stack["Docker Compose"]
      api --> gen["text-to-vrma :8787 / GPU"]
      api --> rec["vrma-to-text :28002 / CPU or GPU"]
      api --> cap["video-to-vrma :28004 / GPU"]
      api --- voice["voice-to-vrma / Python library"]
      voice --> gen
    end
    api --> llm["Motion LLM / translation"]
    voice --> external["ASR / LLM API"]
    camera["SRT / network video"] --> cap
```

## ソースコード

| 場所 | 内容 |
|---|---|
| `motion_api/server.py` | FastAPIの初期化・生成・認識・配信 |
| `motion_api/behavior.py` / `pose_session.py` / `pose.py` | 自律行動，姿勢セッション，姿勢検証 |
| `motion_api/backend.py` / `transport.py` | HTTP通信とストリームの共通処理 |
| `motion_api/settings.py` / `*_env.py` / `env_values.py` | 設定と検証 |
| `motion_api/voice*.py` / `capture.py` / `mcp_api.py` | 音声・映像・MCP |
| `web/` | WebConsoleのモジュール，Nodeテスト |
| `motion_api/ui/` | HTML/CSS，静的JS，生成済み `app.js`，サンプル素材 |
| `tests/` | Pythonテスト |
| `backends/` | 固定Gitサブモジュール |

通常のGitクローンで `make modules` を実行します．差分パッチはGitクローンに適用します．アーカイブにはサブモジュール実体・Git参照がないため，単独で完全なビルドはできません．不要なファイル分割は避け，重複する処理を既存の責務内で共通化します．通信プロトコルとバックエンドの固定先は意図せず変更しないでください．

## ローカルテスト

Python 3.12とNode.js 22を使う例です．

```bash
python3.12 -m venv .venv
source .venv/bin/activate
make modules
python -m pip install -r requirements.txt pytest
python -m pip install ./backends/voice-to-vrma
python -m pytest -q
make test-ui
```

Pythonのテストは主に模擬バックエンドを使います．実際のモデル推論やブラウザ操作の検証とは別です．MCP・音声依存関係がない場合は全テストを実行できません．

## WebConsoleのビルド

```bash
make build-ui
make test-ui
```

`web/app.js` 等がソースです．`motion_api/ui/app.js` はesbuildの生成物なので手動編集しません．Dockerfileはロックファイルに従って自動で再ビルドします．直接Pythonで起動するときは事前に `make build-ui` で生成物を更新します．JavaScriptソース変更をリリースする場合は生成物も更新し，ブラウザを再読み込みして確認してください．`npm run build` はMilo素材とライセンス情報の再生成も含むため，通常のJS改修には `make build-ui` を使用します．

## 稼働中サービスの確認

```bash
make status
make test
make test-mcp
```

`make test` は生成・認識の通常API，SSE，認識WebSocketを実際に呼び出します．必要な推論バックエンドの準備後に実行してください．`make test-mcp` は稼働中のMCP接続を試験します．

## リリース前の確認

- [ ] Python全テスト・Nodeテスト・生成済みWebConsoleのビルド
- [ ] Dockerビルドと既存 `.env`・モデル・Compose名を維持した更新
- [ ] WebConsoleのVRM/VRMA読み込み，手動生成，認識，連続生成
- [ ] 自律行動・立位復帰・再生完了通知・方針変更・割り込み・切断再接続
- [ ] マイク連続指示，音声ファイル，ASR/LLM，カメラ，SRT，録画
- [ ] FusionVRM v0.48.0・MotionAI-DotNet v0.5.0との互換性
- [ ] REST/SSE/WebSocket/MCP，設定の永続化，認証，外部バックエンド
- [ ] Git差分・サブモジュール固定先・日英README・CHANGELOGの確認

テスト結果は実際に実行した範囲を区別してリリースノートに記載します．GPUや実機接続が未確認の場合は明記します．
