# VRM-Motion-Engine

**旧名称：VRM-Motion-API**

モーション生成・認識・リアルタイムモーションキャプチャなどの機能拡充に伴い，VRM-Motion-APIからVRM-Motion-Engineへ名称を変更しました．既存のAPIとの互換性は維持されています．

**VRMキャラクターに身体表現能力を与えるオープンソースのモーションエンジン．**

VRM-Motion-Engineは，自律型AIキャラクターシステム [FusionVRM](https://github.com/takago/FusionVRM) を支えるモーションエンジンです．

新しいモーションを次々と生成しながら，VRMキャラクターをエンドレスに動かし続けることができます．文章・音声指示による動作生成，映像からのリアルタイムモーションキャプチャ，VRMAの動作認識にも対応しています．

FusionVRMに限らず，ゲーム，Unity，Webアプリケーション，AIエージェントなどから利用できる汎用モーション処理基盤です．

REST API・MCP・リアルタイムストリーミングに対応し，Dockerで簡単に導入できます．付属のVRM Motion Engine WebConsoleですぐに各機能を体験できます．

[English](README.en.md) · [Release](https://github.com/takago/VRM-Motion-Engine/releases) · [詳しい使い方](#ドキュメント)

| 機能 | バックエンド |
|---|---|
| 文章 → VRMA | [text-to-vrma](https://github.com/takago/text-to-vrma) |
| 音声指示 → VRMA | [voice-to-vrma](https://github.com/takago/voice-to-vrma) |
| カメラ・映像 → VRMA | [video-to-vrma](https://github.com/takago/video-to-vrma) |
| VRMA → 動作の説明 | [vrma-to-text](https://github.com/takago/vrma-to-text) |

## エンドレスなモーション生成

VRM-Motion-Engineは，モーションを次々と生成しながら，VRMキャラクターをエンドレスに動かし続けることができます．

既存のアニメーションの繰り返し再生ではなく，再生と並行して新しいモーションを生成します．自律型AIキャラクターや対話型アバター，ゲームなどへの応用が可能です．

付属のVRM Motion Engine WebConsoleでは「おまかせ連続」を選択するだけで，この機能を体験できます．

## クイックスタート

### 1. 必要な環境

- Linux x86_64，Git，Make，OpenSSL，Python 3
- Docker Engine，Docker Compose v2.30以降
- 生成・キャプチャにはNVIDIA GPU，対応ドライバ，[NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)

認識はCPUでも実行できます．GPUなしでWebUIのサンプル再生だけ試すこともできます．

### 2. ダウンロードと設定

```bash
git clone --recurse-submodules https://github.com/takago/VRM-Motion-Engine.git
cd VRM-Motion-Engine
make init
```

`make init` が `.env`（APIキーを自動生成）とモデル保存先を作成します．GPU 0を使用する標準構成では，キャプチャを含めて設定ファイルの編集は不要です．音声指示は初期状態では無効です（[有効にする方法](#音声指示を使う)）．

### 3. Dockerで起動

```bash
make config
make up-all
```

**生成・キャプチャはGPU 0，認識はCPU**で起動します．GPUの空き容量が足りない場合は，使いたい機能だけを起動してください．初回はイメージのビルドとAIモデルの取得が行われます．

| 利用目的 | 起動コマンド |
|---|---|
| サンプル再生・APIのみ（GPU不要） | `make up-api` |
| 文章から動作を生成 | `make up-generation` |
| VRMAを認識（CPU） | `make up-recognition` |
| カメラからモーションキャプチャ | `make up-capture` |
| 生成・認識（VIDEO_ENABLED=1ならキャプチャも起動） | `make up` |
| 生成・認識・キャプチャ | `make up-all` |
| 上記すべて，認識もGPU | `make up-all GPU=1` |

映像キャプチャは `.env` の `VIDEO_ENABLED=1` で有効，`VIDEO_ENABLED=0` で無効にできます．`make up-all` と `make up-capture` は明示的に映像を有効にしてローカルサービスを起動します．起動するサービスを減らす場合は先に `make down` を実行してください．GPUの割り当てや外部サーバへの接続は[設定ガイド](docs/setup.md)を参照してください．

### 4. ブラウザで試す

**[http://127.0.0.1:28003/](http://127.0.0.1:28003/)** を開きます．付属のMiloと手振りサンプルはAPIキーなしで再生できます．AI機能を利用するときは，次のコマンドで表示したキーをWebUIの「API接続」に入力してください．

```bash
sed -n 's/^MOTION_API_KEY=//p' .env
```

- **生成**：文章入力に `Wave your right hand.` と入力し，「生成して再生」．
- **認識**：再生中のVRMAを「動作認識」で解析（標準はM2T）．
- **キャプチャ**：Captureタブで `Camera` を選択し，「開始・再接続」を押してカメラを許可．停止後は「録画VRMAを読み込む」で保存や認識ができます．

遠隔サーバの場合は手元のPCで `ssh -N -L 28003:127.0.0.1:28003 user@server` を実行し，同じURLを開きます．Cameraとマイクの利用にはHTTPSまたはlocalhostが必要です．

![VRM Motion Engine WebConsole（生成・認識画面の例）](docs/motion-studio.png)

※ 画面例は改名前のものです．

## 音声指示を使う

OpenAI互換のASR・LLM APIを用意し，`.env` の以下の値を実環境に合わせて変更します．音声指示には生成バックエンドも必要です．

```dotenv
VOICE_ENABLED=1
ASR_BASE_URL=https://asr.example.org/v1
ASR_API_KEY=your-asr-key
ASR_MODEL=whisper
LLM_BASE_URL=https://llm.example.org/v1
LLM_API_KEY=your-llm-key
LLM_MODEL=gemma4
```

```bash
make config
make up-generation
```

WebUIで「マイク ON」を押せば，Silero VADによる発声終了検出で音声指示を連続して利用できます．音声ファイル入力にも対応します．詳しくは[音声設定](docs/voice.md)へ．

## 運用コマンド

| コマンド | 操作 |
|---|---|
| `make status` | 起動状態を確認 |
| `make logs` | ログを表示（Ctrl+Cで表示を終了） |
| `make down` | 全サービスを停止（モデルは保持） |
| `make update` | Gitとサブモジュールを更新 |

部分更新では，稼働中の他サービスを停止・再構築しません．`make up-api` はAPIのみ，`make up-generation` / `make up-recognition` は指定バックエンドのみを更新します（APIが未起動の場合はAPIも起動）．`make up-capture` は映像機能を有効にするためAPIとキャプチャを更新します．全サービスの起動は `make up-all GPU=1`（認識GPU利用時）です．`make up-api` は既に起動中のローカルキャプチャの有効状態を維持します．明示的に無効化する場合は `VIDEO_ENABLED=0 make up-api` とし，管理画面での上書き設定がある場合はそちらも変更してください．

シンボリックリンクからの操作でも実体ディレクトリをComposeのプロジェクトディレクトリに使用します．既存の独自プロジェクト名は `.env` の `COMPOSE_PROJECT_NAME` で固定してください（既存環境の名前は `docker compose ls` で確認）．

既存環境は `make update` 後に `.env` の不足項目を設定し，元の起動コマンドを再実行します．キャプチャを追加する場合は上記のURLを設定して `make up-all` などを使用します．詳細は[更新手順](docs/setup.md#既存環境の更新)へ．

## API・MCP

REST APIとMCPは同じホストとAPIキーを利用します．

| 用途 | エンドポイント |
|---|---|
| モデル一覧 | `GET /v1/models` |
| モーション生成 | `POST /v1/motions/generations` |
| 動作認識 | `POST /v1/motions/descriptions` |
| 音声指示 | `POST /v1/motions/voice` |
| キャプチャ | `POST /v1/motions/captures` |
| MCP（Streamable HTTP） | `/mcp` |

`Authorization: Bearer <MOTION_API_KEY>` で認証します．`/v1/motions/*` は独自拡張です．ストリーミングやcurlのサンプルは[APIガイド](docs/api.md)と[キャプチャ詳細](CAPTURE.md)を参照してください．

## ドキュメント

| 文書 | 内容 |
|---|---|
| [導入・設定](docs/setup.md) | GPUの指定，更新，遠隔利用，トラブル対策 |
| [VRM Motion Engine WebConsole](docs/studio.md) | 連続生成，再生，VRM・VRMA操作 |
| [キャプチャ](CAPTURE.md) | Camera，SRT/RTSP/RTP，録画，API |
| [音声指示](docs/voice.md) | ASR・LLM，TLS，API |
| [REST API・MCP](docs/api.md) | curl，SSE，WebSocket，署名付きURL |
| [システム構成・開発](docs/development.md) | サブモジュール，テスト，WebUIビルド |

## ライセンス・関連技術

各バックエンド・学習済みモデルには配布元の利用条件が適用されます．キャプチャの既定モデルはInstantHMRの `medium-commercial` です．第三者素材・ライブラリの情報は各リポジトリと[WebUIのNOTICE](motion_api/ui/NOTICE.txt)を参照してください．

関連：[FusionVRM](https://github.com/takago/FusionVRM) · [OpenAI-Compat-Gateway](https://github.com/takago/OpenAI-Compat-Gateway)

## v0.11.0: 共通姿勢セッション（開発版）

クライアントから `WS /v1/motions/poses/realtime` に現在の骨格を継続送信できます．
Text/Voice/Videoの生成・推定APIでは `session_id` でセッションの最新姿勢を指定できます．
明示的な `initialPose` があればそちらを優先します．切断または1秒以上更新されていないセッションは409を返します．
単発のVRMA入出力と従来の20ボーン `initialPose` は維持します．
詳細は [姿勢ストリーム仕様](docs/pose-stream-v1.md) を参照してください．
VRM Motion Engine WebConsoleの連続認識は初期値OFFです．有効化すると現在表示している骨格の履歴から認識結果を出力します．

## v0.12.0 — 統合設定・多言語モーション

VRM Motion Engine WebConsole の「統合設定」から共通 LLM/ASR，言語，生成・認識・映像の各サービス設定を管理できます．既存 `.env` は初期値として使用され，WebUI で保存した設定が優先されます．設定は `motion-settings` ボリューム内の権限0600のJSONに保存されます（暗号化保存ではありません）．

- `MOTION_ADMIN_KEY` を通常の `MOTION_API_KEY` と異なる十分長い値に設定してください．既存環境では自動追加しません．新規 `make init` では両方を生成します．
- `/ui/settings.html` は管理者キーで接続します．HTTPS または localhost を利用してください．通常のモーションキーでは管理APIを呼べません．APIキーの取得は不可です．
- 共通設定の `OUTPUT_LANGUAGE=ja` で連続認識・VRMA認識・音声指示の表示を日本語化します．`LANGUAGE=auto` を推奨します．`LLM_BASE_URL` / `LLM_MODEL` / `LLM_API_KEY` を設定してください．`language` と `output_language` の明示指定は上位優先です．英語入力と英語出力は明示すれば翻訳をスキップします．LLM未設定時は auto 入力を従来バックエンドへそのまま渡します．
- 姿勢WebSocketの既定出力言語は次の認識結果から反映されます．明示した `output_language` は接続中優先されます．認識失敗時は原文と `translation_error` を返します．ファイル認識のREST/SSE・旧認識WebSocketも対応します．
- 共通ASR/LLM設定は次の音声処理から反映されます．生成条件は個別リクエストが優先されます．生成ステップの新しい標準は4です．空欄にすると下位生成サービスの標準値を使います．
- 接続URLの変更は旧キーが意図せず別サーバへ送られないように，キーの明示設定または削除が必要です．
- 起動時の映像/認識モデルやStrideなどは保存後，ホスト上で `make apply-settings` を実行し，従来の `make up` / `make up-all`（GPU=1 等を維持）で反映してください．`.motion-managed.compose.json` は自動生成され，Makefile が読み込みます．直接 `docker compose` を使う場合は `-f .motion-managed.compose.json` も追加します．外部ホストの学習モデルはそのホストで再設定してください．GPU割当・モデルディレクトリ・ライセンス同意等は従来のCompose設定です．WebUIからDockerを直接操作しません．
- 既存の各バックエンド単独利用は維持します．翻訳はEngine経由で一元実行し，モデル固有のAPIそのものは変更していません．

管理API: `GET/PATCH /v1/motions/settings`（PATCH: `{revision, changes}`），`POST /v1/motions/settings/test/LLM` / `ASR`（保存済み `/models` の疎通），`GET /v1/motions/settings/status`．通常APIの `GET /v1/motions/defaults` は秘密情報を含みません．管理設定ファイルや生成ComposeをGitに登録しないでください．設定APIは単一のEngineプロセスを前提とします．

### 自律モーション（開発版）

Motion LLM と VRMA-to-Text によるセッション単位の自律行動，立位復帰，行動指針を追加しました．初期状態は OFF です．[通信仕様と Studio の使用方法](docs/behavior-v2.md) を参照してください．

### v0.16.0への更新

行動制御はbehavior-v2専用です．姿勢プロトコルversion 1と姿勢認識は維持します．旧クライアントの自律行動には更新が必要です．Composeの既定プロジェクト名は `vrm-motion-engine` になりました．旧名の既存環境では更新前に実際のプロジェクト名を `.env` の `COMPOSE_PROJECT_NAME` に設定すれば，既存ボリュームとコンテナを引き継げます．新しい名前に移行する場合は旧サービスを停止し，設定・モデルボリュームを移行してから起動してください．`down -v` は実行しないでください．

直接Pythonで起動する場合は `make build-ui` でWebConsoleを再生成してください．Dockerでは通常のビルドに含まれます．
