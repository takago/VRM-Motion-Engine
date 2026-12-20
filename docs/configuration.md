# 統合設定

[README](../README.md) · [導入・運用](setup.md) · [音声](voice.md) · [映像](../CAPTURE.md)

## 設定の場所と優先順位

- `.env`：Composeの起動設定とEngineの初期値．新規環境では `make init` で作成し，既存ファイルは上書きしません．Composeではシェルの同名環境変数が優先されます．
- 管理画面 `/ui/settings.html`：共有LLM/ASR，言語，生成・認識・映像設定を管理します．保存済みの上書き設定はEngineの環境変数より優先されます．
- 個別リクエスト：`language`，`output_language`，生成ステップ，時間など，対応する項目は明示指定が優先されます．

設定は `motion-settings` ボリューム内の `/var/lib/motion-engine/settings.json`（権限0600，暗号化なし）に保存します．`.env`，生成された `.motion-managed.compose.json`，管理設定ファイルやバックアップを公開・コミットしないでください．単一Engineプロセスを前提とします．

## 管理画面への接続

`MOTION_ADMIN_KEY` は `MOTION_API_KEY` と異なる十分長い値を設定します．新規の `make init` は両方のキーを作成しますが，既存環境への自動追加はしません．必要な場合は `openssl rand -hex 32` で生成し，`.env` の `MOTION_ADMIN_KEY` を編集して `make up-api` を実行します．HTTPSまたはlocalhostから管理画面へアクセスしてください．通常のモーション用キーでは設定APIを呼べません．キーは読み取り応答に含まれません．URL変更時には旧キーの誤転送防止のため，対応するキーを明示設定するか削除してください．

## 共通LLM・ASRと言語

| 項目 | 内容 |
|---|---|
| `LLM_BASE_URL` / `LLM_MODEL` / `LLM_API_KEY` | 翻訳・行動計画・音声指示用のOpenAI互換サービス（URLに `/v1` を含める） |
| `ASR_BASE_URL` / `ASR_MODEL` / `ASR_API_KEY` | 音声認識用サービス |
| `LANGUAGE` | 入力言語（`auto` 推奨）．Compose初期値は `MOTION_LANGUAGE` |
| `OUTPUT_LANGUAGE` | 認識・音声指示の表示言語（日本語は `ja`）．Compose初期値は `MOTION_OUTPUT_LANGUAGE` |
| `VOICE_ENABLED` | 音声機能の有効化．LLMのみ使う自律行動には不要 |
| `BEHAVIOR_DEFAULT_POLICY` | 行動指針が空欄の場合の既定指針 |
| `GENERATION_STEPS` / `GENERATION_DURATION` | 生成の既定値（ステップは4，時間は空欄で下位サービスの既定値） |
| `RECOGNITION_WINDOW` / `RECOGNITION_HOP` | 姿勢認識の窓と間隔（既定4秒 / 2秒） |

LLM未設定時は入力言語 `auto` の指示を生成バックエンドへ渡します．英語を明示すれば不要な翻訳を行いません．認識結果の翻訳に失敗した場合は原文と `translation_error` を返します（翻訳が適用される応答）．姿勢認識の既定出力言語は次の認識結果から反映し，接続時に指定した言語はその接続中優先します．TLS設定は[音声ガイド](voice.md)を参照してください．

## 設定変更の反映

| 変更内容 | 反映方法 |
|---|---|
| 共通LLM/ASR，言語，生成・認識の既定値 | 保存後の処理・新規セッションから反映（接続時に確定した値は再接続） |
| バックエンドURL・キー・映像有効化など起動時設定 | Engineの再起動・再作成が必要 |
| 認識モデル・映像モデル・Strideなどローカルバックエンドの起動時設定 | ホストで `make apply-settings`，従来の起動コマンドで再デプロイ |
| GPU割当，モデル保存先，公開ポート，ライセンス同意 | `.env` 等のCompose設定を変更し，再デプロイ |

```bash
make apply-settings
# 現在の構成が生成・認識・キャプチャ，認識GPUの場合
make up-all GPU=1
```

`make apply-settings` は稼働中APIから許可された設定だけを `.motion-managed.compose.json` に出力します．Makefileが自動で読み込みます．直接Composeを使う場合は生成済みファイルも `-f` で指定してください．WebConsoleからDockerソケットは操作しません．外部の推論サーバは外部ホストで設定を反映してください．

## 管理API

| Method | Path | 用途 |
|---|---|---|
| GET / PATCH | `/v1/motions/settings` | 読み取り・更新（PATCHは `{revision, changes}`） |
| POST | `/v1/motions/settings/test/LLM` または `/v1/motions/settings/test/ASR` | 保存済みの設定で `/models` の疎通確認 |
| GET | `/v1/motions/settings/status` | バックエンド状態・音声設定状態 |

通常APIの `GET /v1/motions/defaults` は秘密を含まない既定値を返します．詳細な環境変数は [.env.example](../.env.example) を参照してください．
